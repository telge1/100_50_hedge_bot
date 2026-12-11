"""
Production-equivalent tg8 BE exit path — transport mock only, real executor + OM.

Evidence source: trace session_saved 2026-12-10T12:39:44.886Z (trade_generation 8).
"""

from __future__ import annotations

import json
from copy import deepcopy
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from order_engine.canonical import BybitOrderManager
from research_charts.hlm_live_real_dynamic_be_authorization_v1 import (
    dynamic_be_exit_worker_writes_authorized,
    recover_dynamic_be_exit_coordinator_intent_on_fault,
)
from research_charts.hlm_live_real_execution_v1 import HlmLiveRealExecutor
from research_charts.hlm_live_real_exit_lifecycle_v1 import (
    plan_real_dynamic_exit_sync,
    record_applied_exit_revision,
)
from research_charts.hlm_live_real_exit_sync_v1 import sync_dynamic_exits_to_real_exchange
from research_charts.hlm_live_real_store_v1 import save_real_session
from research_charts.hlm_setup_ledger_v1 import HlmAccountingState
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_trade_coordinator_v1 import (
    ACTION_DYNAMIC_BE_EXIT_SYNC,
    ACTION_ORDER_TRIGGER_AMEND,
    evaluate_trade_coordinator,
    normalize_pending_intent,
    require_coordinator_write_authorization,
)

_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "tg8_be_fault_session_v1.json"
_SYM = "DOGEUSDT"
_LIVE = "hlm-dogeusdt-baee881d-live"
_SETUP = "hlm-dogeusdt"


@pytest.fixture
def tg8_path_env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.delenv("HLM_AUDIT_READ_ONLY", raising=False)
    monkeypatch.delenv("HLM_DIAGNOSTIC_READ_ONLY", raising=False)
    monkeypatch.delenv("HLM_IN_PROCESS_DIAGNOSTIC", raising=False)
    monkeypatch.setenv("HLM_FORBID_LIVE_EXCHANGE_WRITES", "0")
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.delenv("HLM_MOCK_EXECUTION", raising=False)
    monkeypatch.setattr(
        "research_charts.hlm_live_order_terminal_v1.resolve_order_terminal",
        lambda *a, **k: {"ok": True, "terminal_confirmed": True, "status": "Filled"},
    )
    yield


class Tg8TransportOM(BybitOrderManager):
    """Records /v5/position/trading-stop; no outbound HTTP."""

    def __init__(self) -> None:
        super().__init__("", "")
        self.trading_stop_posts: list[dict[str, Any]] = []
        self.responses: list[dict[str, Any]] = []

    def _post(self, path: str, body: str, timeout: int = 10):
        data = json.loads(body) if isinstance(body, str) else dict(body)
        if path.endswith("/position/trading-stop"):
            self.trading_stop_posts.append(data)
            resp = {"retCode": 0, "retMsg": "OK", "result": {}}
            self.responses.append(resp)
            return resp
        return {"retCode": 0, "retMsg": "OK", "result": {}}

    def fetch_open_orders(self, symbol, category="linear"):
        return []

    def fetch_open_orders_direct(self, symbol, order_filter="Order", timeout=5):
        return []

    def fetch_positions(self, symbol, category="linear"):
        sym = str(symbol).upper()
        return [
            {
                "info": {
                    "symbol": sym,
                    "positionIdx": 1,
                    "size": "500",
                    "avgPrice": "0.0485",
                    "side": "Buy",
                },
                "symbol": sym,
                "positionIdx": 1,
                "size": "500",
                "avgPrice": "0.0485",
                "side": "Buy",
            },
            {
                "info": {
                    "symbol": sym,
                    "positionIdx": 2,
                    "size": "250",
                    "avgPrice": "0.04848",
                    "side": "Sell",
                },
                "symbol": sym,
                "positionIdx": 2,
                "size": "250",
                "avgPrice": "0.04848",
                "side": "Sell",
            },
        ]

    def fetch_positions_direct(self, symbol, timeout=5):
        return self.fetch_positions(symbol)


def _load_tg8_session() -> dict[str, Any]:
    doc = json.loads(_FIXTURE.read_text(encoding="utf-8"))
    doc.pop("pending_intent", None)
    return doc


def _ledger_from_snapshot_strings(snap: dict[str, Any]) -> HlmAccountingState:
    return HlmAccountingState(
        hedge_setup_id=_SETUP,
        symbol=_SYM,
        original_main_position_qty=Decimal(str(snap.get("long_qty") or "0")),
        long_qty=Decimal(str(snap.get("long_qty") or "0")),
        long_avg=Decimal(str(snap.get("long_avg") or "0")),
        short_qty=Decimal(str(snap.get("short_qty") or "0")),
        short_avg=Decimal(str(snap.get("short_avg") or "0")),
        realized_gross_pnl=Decimal(str(snap.get("realized_gross_pnl") or "0")),
        fees_paid=Decimal(str(snap.get("fees_paid") or "0")),
        funding_net=Decimal(str(snap.get("funding_net") or "0")),
        fill_count=8,
        ledger_revision=str(snap.get("ledger_revision") or ""),
        data_source="WORKER",
        accounting_status="ok",
    )


def _open_orders_tg8() -> list[dict[str, Any]]:
    return [
        {
            "orderId": "9dbe8191-0000-0000-0000-000000000001",
            "orderStatus": "Untriggered",
            "symbol": _SYM,
            "positionIdx": 2,
            "triggerPrice": "0.04801",
            "qty": "125",
            "leavesQty": "125",
        },
        {
            "orderId": "0033b7ad-354a-4ebc-a301-06f637aa3ec0",
            "orderStatus": "Untriggered",
            "symbol": _SYM,
            "positionIdx": 2,
            "triggerPrice": "0.04771",
            "qty": "125",
            "leavesQty": "125",
        },
    ]


def test_production_typeerror_line_string_take_profit_vs_int():
    """Documents pre-fix OM guard: str TP price vs literal 0 (same as production message)."""
    with pytest.raises(TypeError, match="not supported between instances of 'str' and 'int'"):
        tp = "0.04868035"
        if tp is not None and tp > 0:  # noqa: B015 — intentional repro
            pass


def test_canonical_om_accepts_string_tp_after_decimal_guard():
    om = Tg8TransportOM()
    om.set_full_position_trading_stop(
        symbol=_SYM,
        position_idx=1,
        take_profit="0.04868035",
        stop_loss=None,
    )
    assert len(om.trading_stop_posts) == 1
    assert om.trading_stop_posts[0]["positionIdx"] == 1
    assert om.trading_stop_posts[0]["takeProfit"]


def test_tg8_full_be_path_two_trading_stops(tg8_path_env):
    session = _load_tg8_session()
    snap = session["confirmed_position_snapshot"]
    ledger = _ledger_from_snapshot_strings(snap)
    save_real_session(session)

    preview = {
        "strategy": {"initial_long_tp_price": "0.04801", "entry_type": "Market"},
        "action_lines": [{"hedge_action": "hedge_close_25", "live_line_ref": "hedge-25"}],
    }
    prep = plan_real_dynamic_exit_sync(
        symbol=_SYM,
        setup_id=_SETUP,
        session_doc=session,
        preview=preview,
        ledger=ledger,
        position_snapshot=None,
        existing_legs=session.get("exit_legs") or {},
    )
    assert prep.get("ok")
    be_center = (prep.get("combined_be") or {}).get("price")
    assert be_center == "0.04868034"

    sync = prep.get("sync_plan") or {}
    dl007 = (sync.get("approved_decisions") or {}).get("DL-007") or {}
    long_tp_px = dl007.get("long_tp_price")
    short_sl_px = dl007.get("short_sl_price")
    assert long_tp_px and short_sl_px

    transport = Tg8TransportOM()
    executor = HlmLiveRealExecutor(order_manager=transport)

    auth = dynamic_be_exit_worker_writes_authorized(
        session_doc=session,
        symbol=_SYM,
        live_setup_id=_LIVE,
        accounting=prep["accounting"],
        open_orders=_open_orders_tg8(),
        open_orders_snapshot_ok=True,
        preview=preview,
        stage_coordinator_intent=False,
    )
    assert auth.get("authorized"), auth

    out = sync_dynamic_exits_to_real_exchange(
        symbol=_SYM,
        setup_id=_SETUP,
        accounting=prep["accounting"],
        position_snapshot=None,
        existing_legs=session.get("exit_legs") or {},
        live_setup_id=_LIVE,
        executor=executor,
        exit_levels=prep.get("exit_levels"),
        sync_plan=prep.get("sync_plan"),
        composite_exit_revision=prep.get("composite_exit_revision"),
        session_doc=session,
        open_orders=_open_orders_tg8(),
        open_orders_snapshot_ok=True,
        preview=preview,
    )
    assert out.get("ok"), out

    assert len(transport.trading_stop_posts) == 2
    by_idx = {int(r["positionIdx"]): r for r in transport.trading_stop_posts}
    assert 1 in by_idx and 2 in by_idx
    assert by_idx[1].get("tpslMode") == "Full"
    assert by_idx[1].get("takeProfit") == str(long_tp_px)
    assert by_idx[2].get("tpslMode") == "Full"
    assert by_idx[2].get("stopLoss") == str(short_sl_px)
    assert "order_link_id" not in str(by_idx[1])  # sanitized: body only in posts

    pi = normalize_pending_intent(session.get("pending_intent"))
    assert pi is not None
    assert pi.get("action") == ACTION_DYNAMIC_BE_EXIT_SYNC
    assert pi.get("status") in ("acked", "completed", "discarded")

    record_applied_exit_revision(session, prep["composite_exit_revision"])
    assert session.get("applied_exit_revision") == prep["composite_exit_revision"]

    out_legs = out.get("legs") or {}
    assert (out_legs.get("long_tp") or {}).get("confirmed_price")
    assert (out_legs.get("short_sl") or {}).get("confirmed_price")

    coord = evaluate_trade_coordinator(
        session_doc=session,
        symbol=_SYM,
        live_setup_id=_LIVE,
        accounting_long=prep["accounting"].long_qty,
        accounting_short=prep["accounting"].short_qty,
        open_orders=_open_orders_tg8(),
        open_orders_snapshot_ok=True,
        preview=preview,
    )
    allowed = {row.get("action") for row in coord.get("allowed_actions") or []}
    assert ACTION_ORDER_TRIGGER_AMEND in allowed

    gate = require_coordinator_write_authorization(
        session_doc=session,
        symbol=_SYM,
        live_setup_id=_LIVE,
        action=ACTION_ORDER_TRIGGER_AMEND,
        accounting_long=prep["accounting"].long_qty,
        accounting_short=prep["accounting"].short_qty,
        open_orders=_open_orders_tg8(),
        open_orders_snapshot_ok=True,
        preview=preview,
        source_path="tg8_partial_tp_after_be",
        stage_pending=False,
    )
    assert gate.get("authorized"), gate


def test_be_intent_released_on_local_fault_before_submit(tg8_path_env):
    session = _load_tg8_session()
    session["pending_intent"] = {
        "schema": "p3_pending_intent_v1",
        "action_id": "tc-DYNAMIC_BE_EXIT_SYNC-4cbb82095b3f",
        "action": ACTION_DYNAMIC_BE_EXIT_SYNC,
        "status": "pending",
        "started_at": 1796906384.885715,
        "trade_generation": None,
    }
    recover_dynamic_be_exit_coordinator_intent_on_fault(
        session_doc=session,
        symbol=_SYM,
        live_setup_id=_LIVE,
        action_id="tc-DYNAMIC_BE_EXIT_SYNC-4cbb82095b3f",
        error_type="TypeError",
        message="'>' not supported between instances of 'str' and 'int'",
    )
    pi = normalize_pending_intent(session.get("pending_intent"))
    assert pi.get("status") == "discarded"
    assert pi.get("outcome") == "rejected_or_skipped"


def test_partial_tp_blocked_while_be_pending_intent(tg8_path_env):
    session = _load_tg8_session()
    snap = session["confirmed_position_snapshot"]
    ledger = _ledger_from_snapshot_strings(snap)
    session["pending_intent"] = {
        "schema": "p3_pending_intent_v1",
        "action_id": "tc-DYNAMIC_BE_EXIT_SYNC-4cbb82095b3f",
        "action": ACTION_DYNAMIC_BE_EXIT_SYNC,
        "status": "pending",
        "started_at": 1796906384.885715,
    }
    gate = require_coordinator_write_authorization(
        session_doc=session,
        symbol=_SYM,
        live_setup_id=_LIVE,
        action=ACTION_ORDER_TRIGGER_AMEND,
        accounting_long=ledger.long_qty,
        accounting_short=ledger.short_qty,
        open_orders=_open_orders_tg8(),
        open_orders_snapshot_ok=True,
        preview={"strategy": {}},
        source_path="tg8_partial_tp_while_be_pending",
        stage_pending=True,
    )
    assert not gate.get("authorized"), gate
    assert "pending_intent_in_flight" in str(gate.get("reason") or "")