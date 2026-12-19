"""TG20 baseline restoration — sim-lane drawings, LIVE chart assign, full-hedge preview + START gate."""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))

from research_charts.hlm_hedge_service_v1 import assign_hedge_action  # noqa: E402
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache  # noqa: E402
from research_charts.hlm_live_entry_preparation_v1 import validate_hedge_config  # noqa: E402
from research_charts.hlm_live_preview_sync_v1 import SYNC_SYNCED, assess_preview_sync  # noqa: E402
from research_charts.hlm_live_real_chart_sync_v1 import real_chart_assign  # noqa: E402
from research_charts.hlm_live_service_v1 import live_prepare, validate_preview_doc  # noqa: E402
from research_charts.hlm_live_store_v1 import load_preview  # noqa: E402
from research_charts.hlm_safe_reset_setup_v1 import safe_reset_setup  # noqa: E402
from research_charts.hlm_setup_lane_v1 import LANE_LIVE, classify_drawing_lane  # noqa: E402
from research_charts.workspace_session import reset_workspace_for_tests  # noqa: E402

_SYM = "DOGEUSDT"
_DOGE = {
    "symbol": _SYM,
    "tick_size": "0.00001",
    "qty_step": "1",
    "min_order_qty": "1",
    "min_notional_value": "5",
    "price_scale": 5,
}
_STRATEGY_LINES = [
    ("hedge_open_50", 0.04532, "down"),
    ("hedge_close_25", 0.04475, "down"),
    ("re_hedge_50", 0.04407, "down"),
]
_INITIAL_LONG_TP = ("initial_long_tp", 0.04452, "up")


@pytest.fixture
def tg20_env(monkeypatch, tmp_path):
    from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

    iso = apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    preview = iso["preview"]
    monkeypatch.delenv("HLM_LIVE_MOCK_EXECUTION", raising=False)
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_LIVE_READINESS_MOCK", "1")
    monkeypatch.setenv("HLM_LIVE_V1_POLICY", "1")
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    monkeypatch.setattr(
        "research_charts.hlm_safe_reset_setup_v1._live_exchange_gate_reads_allowed",
        lambda: True,
    )
    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1.fetch_positions",
        lambda sym: {"ok": True, "long": [], "short": []},
    )
    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1.fetch_open_orders",
        lambda sym: {"ok": True, "orders": []},
    )
    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1.private_read_status",
        lambda: {"private_read_enabled": True},
    )
    monkeypatch.setattr(
        "research_charts.hlm_worker_status_v1.load_worker_status",
        lambda: {
            "worker_online": True,
            "ws": {"connected": True, "authenticated": True},
            "last_execution_fault": None,
        },
    )
    monkeypatch.setattr(
        "research_charts.hlm_instrument_precision_v1.fetch_linear_last_price_public",
        lambda _sym: Decimal("0.04600"),
    )
    clear_instrument_cache_for_tests()
    prime_instrument_cache(_SYM, _DOGE)
    ws = reset_workspace_for_tests()
    safe_reset_setup(ws, {"symbol": _SYM, "confirm": True})
    return {"ws": ws, "preview_root": preview, "real_exec": iso["real_exec"], **iso}


def _draw_sim_action(ws, action: str, price: float, direction: str) -> str:
    d = ws._trp["make_hline"](symbol=_SYM, price=float(price), created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    ws.persist_drawings()
    assign_hedge_action(ws, drawing_id=d.drawing_id, hedge_action=action, trigger_direction=direction)
    ws.persist_drawings()
    return d.drawing_id


def _build_chart_assigned_market_preview(ws, preview_root: Path) -> dict:
    """RESET → sim-lane drawings → LIVE chart assign → prepare (no synthetic preview fixture)."""
    for action, price, direction in _STRATEGY_LINES:
        did = _draw_sim_action(ws, action, price, direction)
        real_chart_assign(
            ws,
            {
                "symbol": _SYM,
                "drawing_id": did,
                "hedge_action": action,
                "trigger_direction": direction,
            },
            preview_root=preview_root,
        )
    tp_action, tp_price, tp_dir = _INITIAL_LONG_TP
    tp_did = _draw_sim_action(ws, tp_action, tp_price, tp_dir)
    real_chart_assign(
        ws,
        {
            "symbol": _SYM,
            "drawing_id": tp_did,
            "hedge_action": tp_action,
            "trigger_direction": tp_dir,
        },
        preview_root=preview_root,
    )
    prep = live_prepare(
        ws,
        {
            "symbol": _SYM,
            "planned_long_qty": "500",
            "entry_type": "Market",
            "readiness_variant": "B",
            "force_refresh": False,
        },
    )
    return prep["preview"]


def test_tg20_sim_lane_assign_chart_assign_persists_full_hedge_preview(tg20_env):
    """RESET → sim-lane hedge tags → LIVE chart assign (no pre-stamped LIVE fixtures) → prepare."""
    ws = tg20_env["ws"]
    preview_root = tg20_env["preview_root"]
    preview = _build_chart_assigned_market_preview(ws, preview_root)
    sid = preview["live_setup_id"]
    stored = load_preview(_SYM, sid, root=preview_root)
    assert stored is not None
    actions = {str(ln.get("hedge_action")) for ln in preview.get("action_lines") or []}
    assert actions == {"hedge_open_50", "hedge_close_25", "re_hedge_50"}
    assert preview["strategy"].get("initial_long_tp_price") == "0.04452"
    ok, reasons = validate_hedge_config(preview, require_full_hedge_strategy_legs=True)
    assert ok, reasons
    assess = assess_preview_sync(ws, preview, symbol=_SYM)
    assert assess["status"] == SYNC_SYNCED
    assert "action_line_count_mismatch" not in (assess.get("reasons") or [])
    assert "PREVIEW_SIM_SYNC_STALE" not in (
        validate_preview_doc(preview).get("exchange_blockers") or []
    )


def test_market_entry_overlay_confirmed_position_reference():
    from research_charts.hlm_live_entry_overlay_v1 import build_real_market_entry_fill_overlay
    from research_charts.hlm_live_terminal_order_chart_v1 import overlay_is_confirmed_position_reference

    session = {
        "symbol": _SYM,
        "live_setup_id": "hlm-dogeusdt-baee881d-live",
        "trade_generation": 20,
        "real_session_active": True,
        "confirmed_position_snapshot": {
            "status": "confirmed",
            "trade_generation": 20,
            "long_qty": "500",
            "short_qty": "250",
            "long_avg": "0.0485",
        },
        "order_map": {"live-entry": {"confirmed_limit_price": "0.0485", "trade_generation": 20}},
    }
    row = build_real_market_entry_fill_overlay(
        symbol=_SYM,
        setup_id="hlm-dogeusdt-baee881d-live",
        session=session,
        preview={"strategy": {"entry_type": "Market", "planned_long_qty": "500"}},
    )
    assert row is not None
    assert overlay_is_confirmed_position_reference(row)
    assert row["metadata"]["representation"] == "position_reference"
    assert row["metadata"]["position_qty"] == "500"


def test_full_hedge_validation_requires_three_strategy_legs():
    preview = {
        "strategy": {"preparation_mode": "full_hedge"},
        "action_lines": [
            {
                "hedge_action": "hedge_open_50",
                "live_line_ref": "a",
                "sim_drawing_id": "d1",
            }
        ],
    }
    ok, reasons = validate_hedge_config(preview, require_full_hedge_strategy_legs=True)
    assert not ok
    assert "full_hedge_incomplete_strategy" in reasons


@pytest.mark.timeout(180)
def test_tg20_chart_assign_start_long_hedge_partial_tp_and_rehedge_submits(tg20_env, monkeypatch):
    """Chart-assigned preview → START → long/hedge fills → partial TP + re-hedge exchange submissions."""
    import json
    from decimal import Decimal
    from unittest.mock import MagicMock

    from fixed_cycle_hedge_bot.order_manager import BybitOrderManager
    from research_charts.hlm_hedge_execution_v1 import process_p1hfg_tick
    from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
    from research_charts.hlm_live_exchange_snapshot_v1 import LiveExchangeSnapshot
    from research_charts.hlm_live_order_prepare_v1 import rebuild_order_preparation
    from research_charts.hlm_live_real_execution_v1 import HlmLiveRealExecutor
    from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session
    from research_charts.hlm_live_service_v1 import live_start
    from research_charts.hlm_live_store_v1 import save_preview
    from research_charts.hlm_order_ownership_v1 import setup_order_link_id

    ws = tg20_env["ws"]
    preview_root = tg20_env["preview_root"]
    preview = _build_chart_assigned_market_preview(ws, preview_root)
    sid = str(preview["live_setup_id"])
    base = sid.replace("-live", "")
    rebuild_order_preparation(preview, body={"readiness_variant": "B"})
    preview["execution_locked"] = True
    preview["sync_state"] = {"status": "SYNCED", "reasons": []}
    save_preview(preview, root=preview_root)

    partial_line = next(ln for ln in preview["action_lines"] if ln["hedge_action"] == "hedge_close_25")
    rehedge_line = next(ln for ln in preview["action_lines"] if ln["hedge_action"] == "re_hedge_50")
    hedge_line = next(ln for ln in preview["action_lines"] if ln["hedge_action"] == "hedge_open_50")

    class _ChainOM(BybitOrderManager):
        def __init__(self) -> None:
            super().__init__("", "")
            self.posts: list[tuple[str, dict]] = []
            self._conditional: list[dict] = []

        def _post(self, path: str, body: str, timeout: int = 10):
            data = json.loads(body) if isinstance(body, str) else dict(body)
            self.posts.append((path, data))
            oid = f"oid-{len(self.posts)}"
            if path.endswith("/order/create") and data.get("triggerPrice"):
                self._conditional.append({**data, "orderId": oid, "orderStatus": "Untriggered"})
            return {"retCode": 0, "retMsg": "OK", "result": {"orderId": oid}}

        def fetch_positions_direct(self, symbol, timeout=5):
            return [
                {
                    "symbol": str(symbol).upper(),
                    "positionIdx": 1,
                    "size": "500",
                    "avgPrice": "0.04600",
                },
                {
                    "symbol": str(symbol).upper(),
                    "positionIdx": 2,
                    "size": "250",
                    "avgPrice": "0.04550",
                },
            ]

        def fetch_open_orders_direct(self, symbol, order_filter="Order"):
            return [{"info": row, **row} for row in self._conditional]

        def set_short_take_profit(self, symbol, tp_price, position_size, position_idx=2, trigger_by="LastPrice"):
            self.posts.append(
                (
                    "/v5/position/trading-stop",
                    {
                        "takeProfit": str(tp_price),
                        "tpSize": str(position_size),
                        "tpslMode": "Partial",
                    },
                )
            )
            return {"retCode": 0, "retMsg": "OK", "result": {}}

        def fetch_open_orders(self, symbol, category="linear"):
            return []

        def fetch_open_orders_direct(self, symbol, order_filter="Order"):
            return []

    om = _ChainOM()
    from research_charts.hlm_hedge_worker_snapshot_v1 import WorkerOpenOrdersSnapshot
    from research_charts.hlm_live_real_session_v1 import HlmLiveRealSession

    ex = HlmLiveRealExecutor(order_manager=om)
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_REHEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_SCOPE", "initial_p1hfg")
    monkeypatch.setenv("HLM_AUTONOMOUS_WORKER_ENABLED", "1")
    monkeypatch.setenv("HLM_AUTONOMOUS_OBSERVE_ONLY", "0")
    monkeypatch.delenv("HLM_FORBID_LIVE_EXCHANGE_WRITES", raising=False)
    monkeypatch.setattr(
        "research_charts.hlm_canonical_order_manager_v1.load_canonical_order_manager",
        lambda **k: om,
    )
    monkeypatch.setattr("research_charts.hlm_bybit_readonly_v1._load_order_manager", lambda: om)
    monkeypatch.setattr("research_charts.hlm_live_real_execution_v1._load_order_manager", lambda: om)
    monkeypatch.setattr(
        "research_charts.hlm_live_real_execution_v1.load_canonical_order_manager",
        lambda **k: om,
    )
    monkeypatch.setattr("research_charts.hlm_live_real_session_v1.HlmLiveRealExecutor", lambda *a, **k: ex)
    monkeypatch.setattr("research_charts.hlm_live_real_execution_v1.HlmLiveRealExecutor", lambda *a, **k: ex)
    monkeypatch.setattr(
        "research_charts.hlm_hedge_worker_snapshot_v1.fetch_worker_open_orders",
        lambda sym, executor: WorkerOpenOrdersSnapshot(ok=True, orders=tuple(), source="test"),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_execution_v1._wait_for_order_terminal",
        lambda *a, **k: {"ok": True, "status": "Filled", "order_id": "entry-oid-1"},
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_order_terminal_v1.resolve_order_terminal",
        lambda *a, **k: {"ok": True, "terminal_confirmed": True, "status": "Filled"},
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_flat_position_reconcile_v1.needs_flat_position_lifecycle_reconcile",
        lambda _d: False,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_flat_position_reconcile_v1.maybe_flat_reconcile_at_worker_tick",
        lambda **kw: None,
    )
    monkeypatch.setattr(
        "fixed_cycle_hedge_bot.hlm_symbol_execution_guard_v1.write_guard_symbol",
        lambda **kw: {"ok": True, "symbol": _SYM, "live_armed": True},
    )
    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1.fetch_wallet_balance",
        lambda **k: {"ok": True, "result": {"list": [{"coin": [{"coin": "USDT", "availableBalance": "100000"}]}]}},
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_preflight_v1.fetch_wallet_balance",
        lambda **k: {"ok": True, "result": {"list": [{"coin": [{"coin": "USDT", "availableBalance": "100000"}]}]}},
    )
    snap = LiveExchangeSnapshot(
        symbol=_SYM,
        data_source="TEST",
        variant="B",
        long_qty=Decimal("500"),
        short_qty=Decimal("0"),
        long_avg=None,
        short_avg=None,
        planned_q0=Decimal("500"),
        open_orders=[],
        last_price=Decimal("0.04600"),
        mark_price=Decimal("0.04600"),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_order_prepare_v1.exchange_snapshot_for_preview",
        lambda preview, body: snap,
    )
    monkeypatch.setattr(HlmLiveRealSession, "reconcile_exchange_snapshot", lambda self: snap)
    monkeypatch.setattr(
        "research_charts.hlm_live_real_clean_start_v1.assess_automatic_clean_start_before_real_trade",
        lambda *a, **k: {"blocked": False},
    )
    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1.fetch_positions",
        lambda sym: {"ok": True, "long": [], "short": []},
    )

    ready = validate_preview_doc(load_preview(_SYM, sid, root=preview_root) or preview)
    assert ready.get("ready_for_start"), ready

    sess = HlmLiveRealSession.open(_SYM, sid, preview_root=preview_root)
    sess.executor = ex
    start_out = sess.execute_start(body={"symbol": _SYM, "user_confirmed_real_start": True})
    assert start_out.get("ok"), start_out
    assert start_out.get("real_session_active") is True

    sess0 = load_real_session(_SYM, sid) or {}
    gen = int(sess0.get("trade_generation") or 1)
    link = setup_order_link_id(base, "live-entry", generation=gen)
    sess0.update(
        {
            "symbol": _SYM,
            "live_setup_id": sid,
            "trade_generation": gen,
            "entry_submit_status": "ORDER_CONFIRMED",
            "real_session_active": True,
            "pending_entry_session_active": False,
            "order_map": {LIVE_ENTRY_REF: {"order_id": "entry-oid-1", "order_link_id": link}},
        }
    )
    save_real_session(sess0)

    loaded = load_preview(_SYM, sid, root=preview_root)
    assert loaded is not None
    assert {ln["hedge_action"] for ln in loaded.get("action_lines") or []} == {
        "hedge_open_50",
        "hedge_close_25",
        "re_hedge_50",
    }

    hedge_writes = {"n": 0}

    def _submit_hedge(**kw):
        hedge_writes["n"] += 1
        om.posts.append(
            (
                "/v5/order/create",
                {
                    "side": "Sell",
                    "qty": "250",
                    "triggerPrice": str(hedge_line.get("trigger_price_exchange")),
                },
            )
        )
        return {
            "ok": True,
            "actual_exchange_writes": 1,
            "confirm": {"conditional_confirmed": True, "normalized_status": "untriggered", "order_id": "hedge-oid-1"},
        }

    hedge_out = process_p1hfg_tick(
        symbol=_SYM,
        live_setup_id=sid,
        setup_id=base,
        preview=loaded,
        session_doc={"order_map": {}},
        accounting=MagicMock(long_qty=Decimal("500"), short_qty=Decimal("0")),
        executor=ex,
        open_orders=[],
        open_orders_snapshot_ok=True,
        fresh_positions_fn=lambda **kw: {"long_qty": "500", "short_qty": "0"},
        submit_hedge_fn=_submit_hedge,
    )
    assert hedge_writes["n"] == 1, hedge_out

    tp_calls: list[dict] = []
    rh_calls: list[dict] = []
    session_doc = load_real_session(_SYM, sid) or {}
    session_doc["hedge_lifecycle_p1hfg"] = {
        "hedge_state": "HEDGE_FILLED",
        "hedge_cum_filled_qty": "250",
        "first_tp_done": False,
    }
    session_doc.setdefault("order_map", {})[str(hedge_line["live_line_ref"])] = {
        "order_id": "hedge-oid-1",
        "order_link_id": "h:lnk",
    }

    def _tp(**kw):
        prep = kw["prep"]
        tp_calls.append(prep)
        return {"ok": True, "actual_exchange_writes": 1}

    def _rh(prep, **_kw):
        rh_calls.append(prep)
        return {"ok": True, "actual_exchange_writes": 1, "confirm": {"conditional_confirmed": True, "order_id": "rh-oid-1"}}

    tp_out = process_p1hfg_tick(
        symbol=_SYM,
        live_setup_id=sid,
        setup_id=base,
        preview=loaded,
        session_doc=session_doc,
        accounting=MagicMock(long_qty=Decimal("500"), short_qty=Decimal("250")),
        executor=ex,
        open_orders=[],
        open_orders_snapshot_ok=True,
        submit_hedge_fn=lambda **kw: {"ok": True, "actual_exchange_writes": 0},
        submit_tp_fn=_tp,
        submit_rehedge_fn=_rh,
    )
    assert tp_out.get("lifecycle", {}).get("first_tp_done") is True
    assert tp_calls
    assert tp_calls[0].get("action") == "hedge_close_25"
    assert str(tp_calls[0].get("body", {}).get("takeProfit")) == str(partial_line.get("trigger_price_exchange"))
    assert rh_calls
    assert rh_calls[0].get("action") == "re_hedge_50"
    assert str(rh_calls[0].get("body", {}).get("triggerPrice")) == str(rehedge_line.get("trigger_price_exchange"))