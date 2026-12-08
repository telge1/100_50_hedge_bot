"""Worker trade_generation reset — two consecutive REAL trades, one process, no manual ledger reset."""

from __future__ import annotations

import json
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from fixed_cycle_hedge_bot.order_manager import BybitOrderManager
from research_charts.hlm_hedge_execution_v1 import process_p1hfg_tick
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_flat_position_reconcile_v1 import (
    FLAT_RECONCILE_STATUS,
    reconcile_flat_position_lifecycle_session,
)
from research_charts.hlm_live_order_prepare_v1 import rebuild_order_preparation
from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session
from research_charts.hlm_live_store_v1 import save_preview
from research_charts.hlm_order_ownership_v1 import setup_order_link_id
from research_charts.hlm_setup_actions_v1 import HEDGE_OPEN_50, MAIN_LONG_OPEN
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine, ensure_worker_accounting_matches_session

_SYM = "DOGEUSDT"
_SID = "hlm-dogeusdt-baee881d-live"
_BASE = "hlm-dogeusdt-baee881d"
_HEDGE_REF = "ll-tradegen-hedge"
_HEDGE_LINK_TAG = "hedge-open-50"
_DOGE = {"symbol": _SYM, "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5}


class _HedgeOM(BybitOrderManager):
    def __init__(self) -> None:
        super().__init__("", "")
        self.posts: list[tuple[str, dict]] = []
        self._long = "0"
        self._short = "0"

    def _post(self, path: str, body: str, timeout: int = 10):
        data = json.loads(body) if isinstance(body, str) else body
        self.posts.append((path, data))
        return {"retCode": 0, "retMsg": "OK", "result": {"orderId": f"oid-{len(self.posts)}"}}

    def reconcile_positions(self, symbol: str):
        return {
            "ok": True,
            "long": [{"size": self._long, "symbol": symbol.upper(), "positionIdx": 1}],
            "short": [{"size": self._short, "symbol": symbol.upper(), "positionIdx": 2}],
        }

    def fetch_open_orders(self, symbol, category="linear"):
        return []


def _ws_msgs(exec_id: str, *, link: str, side: str, qty: str, price: str = "0.05", idx: int | None = None) -> list[dict]:
    base: dict = {
        "symbol": _SYM,
        "execId": exec_id,
        "orderId": f"order-{exec_id}",
        "orderLinkId": link,
        "side": side,
        "execQty": qty,
        "execPrice": price,
        "execType": "Trade",
        "execTime": "1700000000001",
        "feeCurrency": "USDT",
    }
    fast = {**base}
    full = {**base, "execFee": "0.01"}
    if idx is not None:
        full["positionIdx"] = idx
    return [
        {"topic": "execution.fast.linear", "data": [fast]},
        {"topic": "execution.linear", "data": [full]},
    ]


def _ingest_pair(engine: HlmWorkerEngine, exec_id: str, *, link: str, side: str, qty: str, idx: int | None) -> list[dict]:
    out: list[dict] = []
    for msg in _ws_msgs(exec_id, link=link, side=side, qty=qty, idx=idx):
        out.extend(engine.ingest_ws_message(msg))
    return out


def _session(*, entry_gen: int = 1, trade_gen: int = 1, active: bool = True) -> dict:
    link = setup_order_link_id(_BASE, "live-entry", generation=entry_gen)
    sess = {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "trade_generation": trade_gen,
        "entry_order_link_generation": entry_gen,
        "entry_submit_status": "ORDER_CONFIRMED" if active else FLAT_RECONCILE_STATUS,
        "real_session_active": active,
        "pending_entry_session_active": False,
        "order_map": {
            LIVE_ENTRY_REF: {"order_id": "entry-1", "order_link_id": link},
        },
        "hedge_lifecycle_p1hfg": {
            "schema": "p1hfg_v1",
            "hedge_state": "HEDGE_PREPARED" if active else None,
            "hedge_cum_filled_qty": "0",
            "first_tp_done": False,
            "blockers": [],
        },
    }
    if active:
        sess["accounting"] = {"long_qty": "500", "short_qty": "0"}
    return sess


def _preview() -> dict:
    p = {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "revision": 1,
        "strategy": {
            "planned_long_qty": "500",
            "entry_type": "Market",
            "preparation_mode": "full_hedge",
            "max_hedge_pct": 50,
        },
        "action_lines": [
            {
                "live_line_ref": _HEDGE_REF,
                "hedge_action": "hedge_open_50",
                "trigger_direction": "down",
                "trigger_price_exchange": "0.049",
                "sim_drawing_id": "d-hedge",
            }
        ],
        "order_plan": [],
        "exchange_snapshot_ref": {
            "symbol": _SYM,
            "last_price": "0.051",
            "mark_price": "0.051",
            "long_qty": "0",
            "short_qty": "0",
        },
    }
    rebuild_order_preparation(p, body={"readiness_variant": "B"})
    return p


@pytest.fixture
def trade_gen_env(tmp_path, monkeypatch):
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache

    paths = apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    worker_dir = paths["ud"] / "hlm_worker"
    worker_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("research_charts.hlm_worker_status_v1.worker_data_dir", lambda: worker_dir)
    monkeypatch.setattr("research_charts.hlm_worker_engine_v1.save_worker_status", lambda *a, **k: None)
    import research_charts.hlm_setup_registry_v1 as reg

    reg._registry_path = lambda: paths["ud"] / "hlm_symbol_setups.json"
    (paths["ud"] / "hlm_symbol_setups.json").write_text(json.dumps({_SYM: _BASE}), encoding="utf-8")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_SCOPE", "initial_p1hfg")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_AUTONOMOUS_OBSERVE_ONLY", "0")
    monkeypatch.setenv("HLM_AUTONOMOUS_WORKER_ENABLED", "1")
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "0")
    monkeypatch.delenv("HLM_FORBID_LIVE_EXCHANGE_WRITES", raising=False)
    clear_instrument_cache_for_tests()
    prime_instrument_cache(_SYM, _DOGE)
    save_preview(_preview(), root=paths["preview"])
    yield paths


def test_two_trades_same_worker_process_resets_ledger_and_hedges(trade_gen_env, monkeypatch):
    iso = trade_gen_env
    om = _HedgeOM()
    hist = MagicMock()
    hist.fetch_order_history.return_value = [
        {"orderId": "entry-1", "orderStatus": "Filled", "cumExecQty": "500", "price": "0.05"}
    ]
    monkeypatch.setattr(
        "research_charts.hlm_live_flat_position_reconcile_v1._readonly_history_order_manager",
        lambda executor=None: hist,
    )

    engine = HlmWorkerEngine()
    engine._require_full = True
    st = engine.ensure_setup(_SYM, _BASE)

    entry1 = setup_order_link_id(_BASE, "live-entry", generation=1)
    hedge1 = setup_order_link_id(_BASE, _HEDGE_LINK_TAG, generation=1)
    save_real_session(_session(entry_gen=1, trade_gen=1), root=iso["real_exec"])

    _ingest_pair(engine, "t1-long", link=entry1, side="Buy", qty="500", idx=1)
    _ingest_pair(engine, "t1-hedge", link=hedge1, side="Sell", qty="250", idx=2)
    st = engine.ensure_setup(_SYM, _BASE)
    assert st.accounting.long_qty == Decimal("500")
    assert st.accounting.short_qty == Decimal("250")

    sess1 = load_real_session(_SYM, _SID, root=iso["real_exec"])
    flat = reconcile_flat_position_lifecycle_session(
        symbol=_SYM,
        live_setup_id=_SID,
        session=sess1,
        executor=om,
        exec_root=iso["real_exec"],
        exchange_snapshot={
            "ok": True,
            "long_qty": 0.0,
            "short_qty": 0.0,
            "open_orders_total": 0,
            "entry_open_matches": 0,
        },
        strict_entry_fill_proof=True,
        operator="test_trade_gen",
        persist_preview=False,
    )
    assert flat.get("released")
    after_flat = load_real_session(_SYM, _SID, root=iso["real_exec"])
    assert after_flat.get("trade_generation") == 2
    assert after_flat.get("entry_submit_status") == FLAT_RECONCILE_STATUS

    engine_trade2 = HlmWorkerEngine()
    engine_trade2._require_full = True
    st2 = engine_trade2.ensure_setup(_SYM, _BASE)
    ensure_worker_accounting_matches_session(engine_trade2, st2, after_flat, executor=om)
    assert st2.accounting.long_qty == Decimal("0")
    assert st2.accounting.short_qty == Decimal("0")
    assert st2.recorded_trade_generation == 2

    entry2 = setup_order_link_id(_BASE, "live-entry", generation=2)
    trade2 = _session(entry_gen=2, trade_gen=2, active=True)
    save_real_session(trade2, root=iso["real_exec"])
    om._long = "500"
    om._short = "0"

    _ingest_pair(engine_trade2, "t2-long", link=entry2, side="Buy", qty="500", idx=1)
    st3 = engine_trade2.ensure_setup(_SYM, _BASE)
    assert st3.accounting.long_qty == Decimal("500")
    assert st3.accounting.short_qty == Decimal("0")
    assert st3.recorded_trade_generation == 2

    delayed = setup_order_link_id(_BASE, _HEDGE_LINK_TAG, generation=1)
    _ingest_pair(engine_trade2, "t1-hedge-delayed", link=delayed, side="Sell", qty="250", idx=2)
    st4 = engine_trade2.ensure_setup(_SYM, _BASE)
    assert st4.accounting.short_qty == Decimal("0")
    assert st4.accounting.long_qty == Decimal("500")

    sess2 = load_real_session(_SYM, _SID, root=iso["real_exec"])
    preview = _preview()
    hedge_calls: list[str] = []

    def _submit_hedge(*, live_line_ref: str) -> dict:
        hedge_calls.append(live_line_ref)
        return {
            "ok": True,
            "actual_exchange_writes": 1,
            "order_id": "hedge-new",
            "confirm": {"ok": True, "status": "CONFIRMED"},
        }

    out = process_p1hfg_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        setup_id=_BASE,
        preview=preview,
        session_doc=sess2,
        accounting=st4.accounting,
        executor=om,
        open_orders=[],
        open_orders_snapshot_ok=True,
        fresh_positions_fn=lambda **kw: {"long_qty": "500", "short_qty": "0"},
        submit_hedge_fn=_submit_hedge,
        submit_tp_fn=lambda **kw: {"ok": True, "actual_exchange_writes": 1},
    )
    assert hedge_calls == [_HEDGE_REF]
    assert out.get("reason") != "hedge_target_satisfied"
    assert int(out.get("actual_exchange_writes") or 0) >= 1
    assert not out.get("trade_coordinator_enforcement")