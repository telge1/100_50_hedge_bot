"""P3A: after a cooperative yield the hedge uses the post-yield position read.

The pre-yield probe must not authorize a hedge. These tests drive the real
hedge tick through the periodic worker. The exchange transport is the test
double; nothing here is a Bybit call.
"""

from __future__ import annotations

import inspect
import threading
from decimal import Decimal
from typing import Any

import pytest

from research_charts.hlm_hedge_lifecycle_v1 import (
    HEDGE_FILLED,
    HEDGE_PARTIALLY_FILLED,
    HEDGE_PREPARED,
    net_initial_hedge_open_qty,
)
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session
from research_charts.hlm_live_store_v1 import save_preview
from research_charts.hlm_setup_cooperative_yield_v1 import personal_amend_lock
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

_SYM = "DOGEUSDT"
_SID = "hlm-dogeusdt-p3a-live"
_BASE = "hlm-dogeusdt-p3a"


def _rows(symbol: str, long_qty: Decimal, short_qty: Decimal) -> list[dict[str, Any]]:
    return [
        {"symbol": symbol, "positionIdx": 1, "side": "Buy", "size": format(long_qty, "f")},
        {"symbol": symbol, "positionIdx": 2, "side": "Sell", "size": format(short_qty, "f")},
    ]


@pytest.fixture()
def env(monkeypatch, tmp_path):
    monkeypatch.setenv("HLM_AUTONOMOUS_WORKER_ENABLED", "0")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")
    monkeypatch.setenv("HLM_AUTONOMOUS_OBSERVE_ONLY", "0")
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "0")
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
    isolated["monkeypatch"] = monkeypatch
    return isolated


def _save(sid: str, *, long_qty: str = "100", short_qty: str = "0", primary: str = "long") -> None:
    save_preview(
        {
            "symbol": _SYM,
            "live_setup_id": sid,
            "revision": 3,
            "strategy": {"planned_long_qty": long_qty, "max_hedge_pct": 50, "preparation_mode": "full_hedge"},
            "action_lines": [
                {
                    "live_line_ref": "ll-hedge-open",
                    "hedge_action": "hedge_open_50",
                    "trigger_direction": "down",
                    "trigger_price_exchange": "0.01000",
                    "sim_drawing_id": "d-hedge",
                }
            ],
            "order_plan": [],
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
            "primary_side": primary,
            "order_map": {LIVE_ENTRY_REF: {"order_id": "entry-1", "order_link_id": "entry-link"}},
            "hedge_lifecycle_p1hfg": {"schema": "p1hfg_v1", "hedge_state": HEDGE_PREPARED, "blockers": []},
            "confirmed_position_snapshot": {
                "schema": "central_position_reconciliation_v1",
                "status": "confirmed",
                "symbol": _SYM,
                "long_qty": long_qty,
                "short_qty": short_qty,
                "ledger_revision": "p3a",
            },
        }
    )


def _drive(
    env,
    *,
    sid: str,
    pre_long: Decimal,
    pre_short: Decimal,
    post_long: Decimal | None,
    post_short: Decimal | None,
    primary: str = "long",
    yield_for_amend: bool = True,
    refresh: Any = None,
    terminal: str | None = None,
    open_orders: list[dict[str, Any]] | None = None,
    priority_fill: bool = False,
    hedge_state: str | None = None,
) -> dict[str, Any]:
    seen: dict[str, Any] = {
        "reads": 0,
        "submits": [],
        "planned": [],
        "use_post": threading.Event(),
        "arm": threading.Event(),
        "ws_acquired": False,
    }
    _save(sid, long_qty=format(pre_long, "f"), short_qty=format(pre_short, "f"), primary=primary)
    if open_orders:
        doc = load_real_session(_SYM, sid) or {}
        for row in open_orders:
            doc.setdefault("order_map", {})[row["live_line_ref"]] = {
                "order_id": row["order_id"],
                "order_link_id": row.get("order_link_id") or row["order_id"],
            }
        save_real_session(doc)

    def _positions(self, symbol, **kwargs):
        seen["reads"] += 1
        if seen["use_post"].is_set() and post_long is not None and refresh is None:
            long_q, short_q = post_long, post_short or Decimal("0")
        else:
            long_q, short_q = pre_long, pre_short
        payload: dict[str, Any] = {
            "ok": True,
            "symbol": symbol,
            "actual_exchange_writes": 0,
            "mocked": True,
            "positions": _rows(symbol, long_q, short_q),
        }
        if seen["use_post"].is_set() and refresh is not None:
            payload = refresh if not callable(refresh) else refresh(symbol)
        return payload

    def _orders(*args, **kwargs):
        seen["arm"].set()
        rows = list(open_orders or [])
        return type("Snap", (), {"ok": True, "orders": rows, "reason": None, "as_list": lambda self: rows})()

    class _Acct:
        hedge_setup_id = _BASE
        symbol = _SYM
        original_main_position_qty = pre_long
        long_qty = pre_long
        short_qty = pre_short
        long_avg = Decimal("0.10")
        short_avg = Decimal("0.11")
        realized_gross_pnl = Decimal("0")
        fees_paid = Decimal("0")
        funding_net = Decimal("0")
        fill_count = 1
        ledger_revision = "p3a"
        data_source = "engine"
        accounting_status = "ok"
        mark_price = Decimal("0.10")

        def to_dict(self):
            return {"long_qty": str(self.long_qty), "short_qty": str(self.short_qty)}

    class _Snap:
        mark_price = Decimal("0.10")
        long_qty = pre_long
        short_qty = pre_short

    class _Engine:
        def __init__(self) -> None:
            self.accounting = _Acct()
            self.position_snapshot = _Snap()
            self.fills: list[Any] = []
            self.open_orders: list[Any] = []
            self.recorded_trade_generation = 15

        def ensure_setup(self, symbol: str, setup_id: str) -> "_Engine":
            return self

        def _position_snapshot(self, st: Any) -> Any:
            return self.position_snapshot

        def ingest_ws_message(self, msg: Any) -> list[Any]:
            return []

    mp = env["monkeypatch"]
    import research_charts.hlm_live_real_execution_v1 as execution

    mp.setattr(execution.HlmLiveRealExecutor, "reconcile_positions", _positions)
    mp.setattr(
        "research_charts.hlm_live_flat_position_reconcile_v1.reconcile_flat_position_lifecycle_session",
        lambda *a, **k: {"skipped": True, "actual_exchange_writes": 0},
    )
    mp.setattr("research_charts.hlm_live_real_worker_bridge_v1._start_ws_listener_if_needed", lambda **k: None)
    mp.setattr("research_charts.hlm_live_real_worker_bridge_v1.get_engine", lambda **k: _Engine())
    mp.setattr("research_charts.hlm_hedge_worker_snapshot_v1.fetch_worker_open_orders", _orders)
    mp.setattr("research_charts.workspace_session.get_workspace", lambda: None)
    mp.setattr(
        "research_charts.hlm_hedge_worker_snapshot_v1.should_run_p1hfg_worker_tick",
        lambda **k: (True, "p3a"),
    )
    mp.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1.sync_dynamic_exits_to_real_exchange",
        lambda **k: {"ok": True, "actual_exchange_writes": 0, "writes": []},
    )
    mp.setattr(
        "research_charts.hlm_live_real_dynamic_be_authorization_v1.dynamic_be_exit_worker_writes_authorized",
        lambda **k: {"authorized": False, "reason": "p3a_be_off"},
    )

    real_qty = net_initial_hedge_open_qty

    def _qty(**kwargs):
        if any(frame.function == "process_p1hfg_tick" for frame in inspect.stack()):
            seen["planned"].append(kwargs.get("long_qty"))
        return real_qty(**kwargs)

    mp.setattr("research_charts.hlm_hedge_execution_v1.net_initial_hedge_open_qty", _qty)

    def _submit(self, **kwargs):
        seen["submits"].append(kwargs)
        return {
            "ok": True,
            "actual_exchange_writes": 1,
            "confirm": {"ok": True, "conditional_confirmed": True, "order_id": "h-p3a"},
        }

    mp.setattr("research_charts.hlm_live_real_session_v1.HlmLiveRealSession.submit_line_order", _submit)

    from research_charts.hlm_autonomous_worker_v1 import reconcile_owned_session

    box: dict[str, Any] = {}
    def _worker() -> None:
        try:
            box["out"] = reconcile_owned_session(_SYM, sid, exec_root=env["real_exec"])
        except Exception as exc:
            box["error"] = type(exc).__name__ + ": " + str(exc)

    worker = threading.Thread(target=_worker, daemon=True)
    worker.start()
    if yield_for_amend:
        assert seen["arm"].wait(timeout=5)
        if priority_fill:
            from research_charts.hlm_live_worker_queue_v1 import serialized_setup

            def _fill() -> None:
                with serialized_setup(_SYM, sid, blocking=True) as acquired:
                    seen["ws_acquired"] = bool(acquired)

            threading.Thread(target=_fill, daemon=True).start()

        def _amend():
            with personal_amend_lock(_SYM, sid, kind="entry_native_trigger"):
                seen["use_post"].set()
                doc = load_real_session(_SYM, sid) or {}
                if terminal:
                    doc["trade_lifecycle_status"] = terminal
                elif post_long is not None:
                    snap = dict(doc.get("confirmed_position_snapshot") or {})
                    snap["long_qty"] = format(post_long, "f")
                    snap["short_qty"] = format(post_short or Decimal("0"), "f")
                    doc["confirmed_position_snapshot"] = snap
                if hedge_state:
                    doc["hedge_lifecycle_p1hfg"] = {
                        "schema": "p1hfg_v1",
                        "hedge_state": hedge_state,
                        "blockers": [],
                    }
                save_real_session(doc)

        threading.Thread(target=_amend, daemon=True).start()
    worker.join(8)
    tick = (box.get("out") or {}).get("worker_tick") or (box.get("out") or {}).get("worker_tick_error") or {}
    hedge = tick.get("p1hfg_hedge_tick") or {}
    return {
        "out": box.get("out"),
        "tick": tick,
        "hedge": hedge,
        "reason": hedge.get("reason") or tick.get("yield_recovery"),
        "state": hedge.get("long_position_state"),
        "long_qty": (hedge.get("long_position_assessment") or {}).get("long_qty"),
        "planned": seen["planned"],
        "submits": seen["submits"],
        "writes": int((box.get("out") or {}).get("actual_exchange_writes") or 0),
        "reads": seen["reads"],
        "continuation": tick.get("continuation"),
        "snapshot": (tick.get("confirmed_position_snapshot") or {}),
        "sid": sid,
        "error": box.get("error"),
        "ws_acquired": seen.get("ws_acquired"),
    }


def test_flat_after_yield_does_not_authorize_the_pre_yield_hedge(env):
    row = _drive(
        env,
        sid=_SID + "-flat",
        pre_long=Decimal("100"),
        pre_short=Decimal("0"),
        post_long=Decimal("0"),
        post_short=Decimal("0"),
    )
    assert row["error"] is None, row
    assert row["reason"] in ("no_confirmed_long", "hedge_cancel_blocked_zero_long_with_confirmed_entry"), row
    assert row["planned"] == [], row
    assert row["submits"] == [], row
    assert Decimal(str(row["snapshot"].get("long_qty") or "0")) == Decimal("0")


@pytest.mark.parametrize("post", [Decimal("60"), Decimal("20"), Decimal("1")])
def test_shrunk_position_sizes_the_hedge_from_the_post_yield_qty(env, post):
    row = _drive(
        env,
        sid=_SID + "-shrink-" + format(post, "f"),
        pre_long=Decimal("100"),
        pre_short=Decimal("0"),
        post_long=post,
        post_short=Decimal("0"),
    )
    assert row["planned"], row
    assert all(qty != Decimal("100") for qty in row["planned"]), row
    assert row["planned"][0] == post
    expected = net_initial_hedge_open_qty(long_qty=post, short_qty=Decimal("0"), step=Decimal("1"))
    if expected.get("ok"):
        assert row["submits"], row
    else:
        assert row["submits"] == [], row


def test_increased_position_uses_the_new_long_not_100(env):
    row = _drive(
        env,
        sid=_SID + "-up",
        pre_long=Decimal("100"),
        pre_short=Decimal("0"),
        post_long=Decimal("150"),
        post_short=Decimal("0"),
    )
    assert row["planned"][0] == Decimal("150"), row
    assert row["submits"], row


def test_unchanged_position_authorizes_one_hedge(env):
    row = _drive(
        env,
        sid=_SID + "-same",
        pre_long=Decimal("100"),
        pre_short=Decimal("0"),
        post_long=Decimal("100"),
        post_short=Decimal("0"),
    )
    assert row["planned"][0] == Decimal("100"), row
    assert [s for s in row["submits"] if s.get("live_line_ref") == "ll-hedge-open"].__len__() == 1


def test_no_yield_uses_the_confirmed_pre_tick_position_once(env):
    row = _drive(
        env,
        sid=_SID + "-noyield",
        pre_long=Decimal("100"),
        pre_short=Decimal("0"),
        post_long=None,
        post_short=None,
        yield_for_amend=False,
    )
    yielded = _drive(
        env,
        sid=_SID + "-yielded",
        pre_long=Decimal("100"),
        pre_short=Decimal("0"),
        post_long=Decimal("100"),
        post_short=Decimal("0"),
    )
    assert row["planned"][0] == Decimal("100"), row
    assert len([s for s in row["submits"] if s.get("live_line_ref") == "ll-hedge-open"]) == 1
    assert yielded["reads"] == row["reads"] + 1, (row["reads"], yielded["reads"])


@pytest.mark.parametrize(
    "payload",
    [
        {"ok": False, "reason": "timeout", "actual_exchange_writes": 0},
        {"ok": False, "reason": "rejected", "actual_exchange_writes": 0},
        {"ok": True, "positions": "malformed", "actual_exchange_writes": 0},
        {"ok": True, "actual_exchange_writes": 0},
        {
            "ok": True,
            "actual_exchange_writes": 0,
            "positions": [
                {"symbol": _SYM, "positionIdx": 1, "side": "Buy", "size": "100"},
                {"symbol": _SYM, "positionIdx": 1, "side": "Buy", "size": "40"},
            ],
        },
    ],
)
def test_unconfirmed_post_yield_read_does_not_authorize_the_stale_hedge(env, payload):
    label = str(payload.get("reason") or type(payload.get("positions")).__name__)
    row = _drive(
        env,
        sid=_SID + "-bad-" + label,
        pre_long=Decimal("100"),
        pre_short=Decimal("0"),
        post_long=Decimal("0"),
        post_short=Decimal("0"),
        refresh=payload,
    )
    assert row["submits"] == [], row
    assert row["planned"] == [], row
    assert row["continuation"] == "safe_reconcile_recovery", row
    saved = load_real_session(_SYM, row["sid"]) or {}
    snap = saved.get("confirmed_position_snapshot") or {}
    assert snap.get("status") != "confirmed", snap
    assert Decimal(str(snap.get("long_qty") or "0")) != Decimal("100")


def test_short_primary_flat_long_does_not_reuse_a_stale_long(env):
    row = _drive(
        env,
        sid=_SID + "-short",
        pre_long=Decimal("100"),
        pre_short=Decimal("80"),
        post_long=Decimal("0"),
        post_short=Decimal("40"),
        primary="short",
    )
    assert row["planned"] == [], row
    assert row["submits"] == [], row
    assert Decimal(str(row["snapshot"].get("short_qty") or "-1")) == Decimal("40")


def test_terminal_session_during_the_handoff_does_not_write(env):
    row = _drive(
        env,
        sid=_SID + "-term",
        pre_long=Decimal("100"),
        pre_short=Decimal("0"),
        post_long=Decimal("100"),
        post_short=Decimal("0"),
        terminal="cancelled",
    )
    assert row["submits"] == [], row
    assert row["planned"] == [], row


def test_existing_hedge_order_is_not_reopened_from_the_old_qty(env):
    row = _drive(
        env,
        sid=_SID + "-existing",
        pre_long=Decimal("100"),
        pre_short=Decimal("0"),
        post_long=Decimal("60"),
        post_short=Decimal("0"),
        open_orders=[
            {
                "live_line_ref": "ll-hedge-open",
                "order_id": "hedge-1",
                "order_link_id": "hedge-link",
                "reduce_only": False,
            }
        ],
    )
    assert all(qty != Decimal("100") for qty in row["planned"]), row
    hedge_submits = [s for s in row["submits"] if s.get("live_line_ref") == "ll-hedge-open"]
    assert hedge_submits == [], row
    assert Decimal(str(row["snapshot"].get("long_qty") or "0")) == Decimal("60")


def test_priority_fill_during_the_handoff_closes_the_position_before_the_hedge(env):
    row = _drive(
        env,
        sid=_SID + "-ws",
        pre_long=Decimal("100"),
        pre_short=Decimal("0"),
        post_long=Decimal("0"),
        post_short=Decimal("0"),
        priority_fill=True,
    )
    assert row["ws_acquired"] is True
    assert row["submits"] == [], row
    assert row["planned"] == [], row


def test_partially_filled_hedge_is_not_reopened_from_the_pre_yield_qty(env):
    row = _drive(
        env,
        sid=_SID + "-partial",
        pre_long=Decimal("100"),
        pre_short=Decimal("30"),
        post_long=Decimal("60"),
        post_short=Decimal("30"),
        hedge_state=HEDGE_PARTIALLY_FILLED,
        open_orders=[
            {
                "live_line_ref": "ll-hedge-open",
                "order_id": "hedge-1",
                "order_link_id": "hedge-link",
                "reduce_only": False,
            },
            {
                "live_line_ref": "ll-partial-tp",
                "order_id": "tp-1",
                "order_link_id": "tp-link",
                "reduce_only": True,
            },
        ],
    )
    assert row["error"] is None, row
    assert row["planned"] == [], row
    assert [s for s in row["submits"] if s.get("live_line_ref") == "ll-hedge-open"] == [], row
    assert Decimal(str(row["snapshot"].get("long_qty") or "0")) == Decimal("60")


def test_hedge_filled_during_the_handoff_is_not_reopened(env):
    row = _drive(
        env,
        sid=_SID + "-filled",
        pre_long=Decimal("100"),
        pre_short=Decimal("0"),
        post_long=Decimal("60"),
        post_short=Decimal("0"),
        hedge_state=HEDGE_FILLED,
    )
    assert row["planned"] == [], row
    assert row["submits"] == [], row
    assert Decimal(str(row["snapshot"].get("long_qty") or "0")) == Decimal("60")
