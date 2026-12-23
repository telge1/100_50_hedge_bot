"""TG48 — stale BE plan must not overwrite fresher manual override on disk (19:24:26–28Z class)."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from order_engine.canonical import BybitOrderManager

from research_charts.hlm_live_real_execution_v1 import HlmLiveRealExecutor
from research_charts.hlm_live_real_exit_sync_v1 import sync_dynamic_exits_to_real_exchange
from research_charts.hlm_live_real_store_v1 import save_real_session
from research_charts.hlm_setup_ledger_v1 import HlmAccountingState
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

_SYM = "DOGEUSDT"
_LIVE = "hlm-dogeusdt-tg48-live"
_SETUP = "hlm-dogeusdt-tg48"


class Tg48StopOM(BybitOrderManager):
    def __init__(self) -> None:
        super().__init__("", "")
        self.trading_stop_posts: list[dict[str, Any]] = []

    def _post(self, path: str, body: str, timeout: int = 10):
        data = json.loads(body) if isinstance(body, str) else dict(body)
        if path.endswith("/position/trading-stop"):
            self.trading_stop_posts.append(data)
            return {"retCode": 0, "retMsg": "OK", "result": {}}
        return {"retCode": 0, "retMsg": "OK", "result": {}}

    def set_full_position_trading_stop(
        self,
        symbol: str,
        position_idx: int,
        take_profit=None,
        stop_loss=None,
        trigger_by: str = "LastPrice",
    ):
        body = {
            "symbol": str(symbol).upper(),
            "positionIdx": int(position_idx),
            "tpslMode": "Full",
        }
        if take_profit not in (None, ""):
            body["takeProfit"] = str(take_profit)
        if stop_loss not in (None, ""):
            body["stopLoss"] = str(stop_loss)
        return self._post("/v5/position/trading-stop", json.dumps(body))

    def fetch_open_orders(self, symbol, category="linear"):
        return []

    def fetch_positions(self, symbol, category="linear"):
        sym = str(symbol).upper()
        return [
            {"info": {"symbol": sym, "positionIdx": 1, "size": "500"}, "symbol": sym},
            {"info": {"symbol": sym, "positionIdx": 2, "size": "250"}, "symbol": sym},
        ]


def _acct() -> HlmAccountingState:
    return HlmAccountingState(
        hedge_setup_id=_SETUP,
        symbol=_SYM,
        original_main_position_qty=Decimal("500"),
        long_qty=Decimal("500"),
        long_avg=Decimal("0.0478"),
        short_qty=Decimal("250"),
        short_avg=Decimal("0.0478"),
        realized_gross_pnl=Decimal("0"),
        fees_paid=Decimal("0"),
        funding_net=Decimal("0"),
        fill_count=2,
        ledger_revision="tg48",
        data_source="WORKER",
        accounting_status="ok",
    )


def _prep(*, leg: str, price: str) -> dict[str, Any]:
    idx = 1 if leg == "long_tp" else 2
    body: dict[str, Any] = {"positionIdx": idx, "symbol": _SYM, "tpslMode": "Full"}
    if leg == "long_tp":
        body["takeProfit"] = price
    else:
        body["stopLoss"] = price
    return {"ok": True, "status": "PREPARED", "body": body}


@pytest.fixture
def env(tmp_path, monkeypatch):
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    monkeypatch.setattr(
        "research_charts.hlm_live_real_dynamic_be_authorization_v1.dynamic_be_exit_worker_writes_authorized",
        lambda **kw: {"authorized": True, "enforcement": "off"},
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_initial_tp_authorization_v1.initial_long_tp_worker_writes_authorized",
        lambda **kw: {"authorized": True, "enforcement": "off"},
    )
    yield iso


def test_tg48_stale_plan_skips_long_tp_not_short_when_independent(env, monkeypatch):
    """Replay: disk override 0.04783 on long_tp; stale plan 0.04795; short still at plan."""
    fresh = {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "trade_generation": 48,
        "real_session_active": True,
        "manual_exit_overrides": {"long_tp": "0.04783"},
        "exit_legs": {
            "long_tp": {"confirmed_price": "0.04783", "confirmation_status": "exchange_confirmed"},
        },
    }
    save_real_session(fresh, root=env["real_exec"])
    stale_sess = dict(fresh)
    stale_sess["manual_exit_overrides"] = {"long_tp": "0.04795", "short_sl": "0.04795"}

    stale_plan = {
        "status": "PREPARED",
        "long_tp_price": "0.04795",
        "short_sl_price": "0.04781",
        "legs": {
            "long_tp": _prep(leg="long_tp", price="0.04795"),
            "short_sl": _prep(leg="short_sl", price="0.04781"),
        },
    }

    om = Tg48StopOM()
    executor = HlmLiveRealExecutor(order_manager=om)

    out = sync_dynamic_exits_to_real_exchange(
        symbol=_SYM,
        setup_id=_SETUP,
        accounting=_acct(),
        position_snapshot=None,
        existing_legs=fresh["exit_legs"],
        live_setup_id=_LIVE,
        executor=executor,
        sync_plan=stale_plan,
        session_doc=stale_sess,
        exit_levels={"exit_phase": "dynamic"},
        composite_exit_revision="tg48-stale-replay",
    )
    assert out.get("ok")
    long_row = (out.get("legs") or {}).get("long_tp") or {}
    assert long_row.get("skipped_stale_override") is True
    assert long_row.get("fresh_override_price") == "0.04783"
    assert "submit" not in long_row
    posts = [p for p in om.trading_stop_posts if p.get("positionIdx") == 1]
    assert posts == []
    short_posts = [p for p in om.trading_stop_posts if p.get("positionIdx") == 2]
    assert len(short_posts) == 1


def test_fill_clear_allows_be_submit_when_override_missing(env):
    doc = {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "trade_generation": 48,
        "real_session_active": True,
        "manual_exit_overrides": {},
        "exit_legs": {},
    }
    save_real_session(doc, root=env["real_exec"])
    plan = {
        "status": "PREPARED",
        "long_tp_price": "0.04781",
        "short_sl_price": "0.04781",
        "legs": {
            "long_tp": _prep(leg="long_tp", price="0.04781"),
            "short_sl": _prep(leg="short_sl", price="0.04781"),
        },
    }
    om = Tg48StopOM()
    out = sync_dynamic_exits_to_real_exchange(
        symbol=_SYM,
        setup_id=_SETUP,
        accounting=_acct(),
        position_snapshot=None,
        existing_legs={},
        live_setup_id=_LIVE,
        executor=HlmLiveRealExecutor(order_manager=om),
        sync_plan=plan,
        session_doc=doc,
        exit_levels={"exit_phase": "dynamic"},
    )
    assert out.get("ok")
    assert len(om.trading_stop_posts) == 2
    assert (out.get("legs") or {}).get("long_tp", {}).get("skipped_stale_override") is not True


def test_matching_override_unchanged_shortcut_still_applies(env):
    doc = {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "manual_exit_overrides": {"long_tp": "0.04795"},
        "exit_legs": {
            "long_tp": {
                "confirmed_price": "0.04795",
                "confirmation_status": "exchange_confirmed",
            },
        },
    }
    save_real_session(doc, root=env["real_exec"])
    plan = {
        "status": "PREPARED",
        "long_tp_price": "0.04795",
        "legs": {"long_tp": _prep(leg="long_tp", price="0.04795")},
    }
    om = Tg48StopOM()
    out = sync_dynamic_exits_to_real_exchange(
        symbol=_SYM,
        setup_id=_SETUP,
        accounting=_acct(),
        position_snapshot=None,
        existing_legs=doc["exit_legs"],
        live_setup_id=_LIVE,
        executor=HlmLiveRealExecutor(order_manager=om),
        sync_plan=plan,
        session_doc=doc,
        exit_levels={"exit_phase": "dynamic"},
    )
    assert out.get("ok")
    assert om.trading_stop_posts == []
    assert (out.get("legs") or {}).get("long_tp", {}).get("unchanged") is True


def test_manual_drag_leg_bypasses_stale_guard(env):
    fresh = {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "manual_exit_overrides": {"long_tp": "0.04783"},
        "exit_legs": {},
    }
    save_real_session(fresh, root=env["real_exec"])
    plan = {
        "status": "PREPARED",
        "long_tp_price": "0.04795",
        "legs": {"long_tp": _prep(leg="long_tp", price="0.04783")},
    }
    om = Tg48StopOM()
    out = sync_dynamic_exits_to_real_exchange(
        symbol=_SYM,
        setup_id=_SETUP,
        accounting=_acct(),
        position_snapshot=None,
        existing_legs={},
        live_setup_id=_LIVE,
        executor=HlmLiveRealExecutor(order_manager=om),
        sync_plan=plan,
        session_doc=fresh,
        manual_drag_leg="long_tp",
        manual_drag_price=Decimal("0.04783"),
        exit_levels={"exit_phase": "initial"},
    )
    assert out.get("ok")
    assert len(om.trading_stop_posts) == 1


def test_fresh_session_read_failure_skips_leg(env, monkeypatch):
    monkeypatch.setattr(
        "research_charts.hlm_live_real_store_v1.load_real_session",
        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("disk")),
    )
    doc = {"symbol": _SYM, "live_setup_id": _LIVE, "manual_exit_overrides": {"long_tp": "0.04783"}}
    plan = {
        "status": "PREPARED",
        "long_tp_price": "0.04795",
        "legs": {"long_tp": _prep(leg="long_tp", price="0.04795")},
    }
    om = Tg48StopOM()
    out = sync_dynamic_exits_to_real_exchange(
        symbol=_SYM,
        setup_id=_SETUP,
        accounting=_acct(),
        position_snapshot=None,
        existing_legs={},
        live_setup_id=_LIVE,
        executor=HlmLiveRealExecutor(order_manager=om),
        sync_plan=plan,
        session_doc=doc,
        exit_levels={"exit_phase": "dynamic"},
    )
    leg = (out.get("legs") or {}).get("long_tp") or {}
    assert leg.get("reason") == "fresh_session_read_failed"
    assert om.trading_stop_posts == []