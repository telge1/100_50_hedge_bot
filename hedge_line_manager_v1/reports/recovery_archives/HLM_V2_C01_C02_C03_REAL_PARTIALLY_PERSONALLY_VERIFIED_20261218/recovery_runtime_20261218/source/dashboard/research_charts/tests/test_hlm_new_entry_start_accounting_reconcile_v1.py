"""Pre-entry worker ledger reconcile — reproduce 2026-12-08 stale 1000/250 on flat session."""

from __future__ import annotations

import json
from decimal import Decimal

import pytest

from fixed_cycle_hedge_bot.order_manager import BybitOrderManager
from research_charts.hlm_hedge_execution_v1 import process_p1hfg_tick
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_flat_position_reconcile_v1 import FLAT_RECONCILE_STATUS
from research_charts.hlm_live_order_prepare_v1 import rebuild_order_preparation
from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session
from research_charts.hlm_live_store_v1 import save_preview
from research_charts.hlm_order_ownership_v1 import setup_order_link_id
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_worker_engine_v1 import (
    HlmWorkerEngine,
    reconcile_stale_worker_accounting_before_new_entry,
)

_SYM = "DOGEUSDT"
_SID = "hlm-dogeusdt-baee881d-live"
_BASE = "hlm-dogeusdt-baee881d"
_HEDGE_REF = "ll-baee-hedge-open"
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


def _ws_msgs(exec_id: str, *, link: str, side: str, qty: str, idx: int | None) -> list[dict]:
    base: dict = {
        "symbol": _SYM,
        "execId": exec_id,
        "orderId": f"order-{exec_id}",
        "orderLinkId": link,
        "side": side,
        "execQty": qty,
        "execPrice": "0.05",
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


def _ingest_pair(engine: HlmWorkerEngine, exec_id: str, *, link: str, side: str, qty: str, idx: int) -> None:
    for msg in _ws_msgs(exec_id, link=link, side=side, qty=qty, idx=idx):
        engine.ingest_ws_message(msg)


def _flat_session(*, trade_gen: int = 1) -> dict:
    return {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "trade_generation": trade_gen,
        "entry_submit_status": FLAT_RECONCILE_STATUS,
        "entry_terminal_outcome": "position_flat_externally",
        "real_session_active": False,
        "pending_entry_session_active": False,
        "order_map": {},
        "hedge_lifecycle_p1hfg": {
            "schema": "p1hfg_v1",
            "hedge_state": None,
            "hedge_cum_filled_qty": "0",
            "first_tp_done": False,
            "blockers": [],
        },
    }


def _active_session(*, entry_gen: int = 1, trade_gen: int = 1) -> dict:
    link = setup_order_link_id(_BASE, "live-entry", generation=entry_gen)
    return {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "trade_generation": trade_gen,
        "entry_order_link_generation": entry_gen,
        "entry_submit_status": "ORDER_CONFIRMED",
        "real_session_active": True,
        "pending_entry_session_active": False,
        "order_map": {LIVE_ENTRY_REF: {"order_id": "entry-new", "order_link_id": link}},
        "accounting": {"long_qty": "500", "short_qty": "0"},
        "hedge_lifecycle_p1hfg": {
            "schema": "p1hfg_v1",
            "hedge_state": "HEDGE_PREPARED",
            "hedge_cum_filled_qty": "0",
            "first_tp_done": False,
            "blockers": [],
        },
    }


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
def stale_ledger_env(tmp_path, monkeypatch):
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


def test_flat_session_stale_ledger_cleared_before_entry_and_hedges(stale_ledger_env):
    iso = stale_ledger_env
    om = _HedgeOM()

    engine = HlmWorkerEngine()
    engine._require_full = True
    entry_old = setup_order_link_id(_BASE, "live-entry", generation=1)
    hedge_old = setup_order_link_id(_BASE, _HEDGE_LINK_TAG, generation=1)
    _ingest_pair(engine, "stale-long-1", link=entry_old, side="Buy", qty="500", idx=1)
    _ingest_pair(engine, "stale-hedge-1", link=hedge_old, side="Sell", qty="250", idx=2)
    _ingest_pair(engine, "stale-long-2", link=entry_old, side="Buy", qty="500", idx=1)
    st = engine.ensure_setup(_SYM, _BASE)
    assert st.accounting.long_qty == Decimal("1000")
    assert st.accounting.short_qty == Decimal("250")
    assert st.recorded_trade_generation is None or st.recorded_trade_generation == 1
    st.recorded_trade_generation = 1
    engine._persist_fills(st)

    flat = _flat_session(trade_gen=1)
    save_real_session(flat, root=iso["real_exec"])

    recon = reconcile_stale_worker_accounting_before_new_entry(
        flat,
        symbol=_SYM,
        live_setup_id=_SID,
        long_qty=Decimal("0"),
        short_qty=Decimal("0"),
        open_orders=[],
        executor=om,
    )
    assert recon.get("retired") is True
    assert recon.get("ok") is True

    engine2 = HlmWorkerEngine()
    engine2._require_full = True
    st2 = engine2.ensure_setup(_SYM, _BASE)
    assert st2.accounting.long_qty == Decimal("0")
    assert st2.accounting.short_qty == Decimal("0")
    assert st2.recorded_trade_generation == 1

    entry_new = setup_order_link_id(_BASE, "live-entry", generation=2)
    save_real_session(_active_session(entry_gen=2, trade_gen=1), root=iso["real_exec"])
    om._long = "500"
    _ingest_pair(engine2, "new-long", link=entry_new, side="Buy", qty="500", idx=1)
    st3 = engine2.ensure_setup(_SYM, _BASE)
    assert st3.accounting.long_qty == Decimal("500")
    assert st3.accounting.short_qty == Decimal("0")

    sess = load_real_session(_SYM, _SID, root=iso["real_exec"])
    preview = _preview()
    hedge_calls: list[str] = []
    tp_calls = 0

    def _submit_hedge(*, live_line_ref: str) -> dict:
        hedge_calls.append(live_line_ref)
        return {
            "ok": True,
            "actual_exchange_writes": 1,
            "order_id": "hedge-stop",
            "confirm": {"ok": True, "status": "CONFIRMED"},
        }

    def _submit_tp(**_kw) -> dict:
        nonlocal tp_calls
        tp_calls += 1
        return {"ok": True, "actual_exchange_writes": 1}

    out = process_p1hfg_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        setup_id=_BASE,
        preview=preview,
        session_doc=sess,
        accounting=st3.accounting,
        executor=om,
        open_orders=[],
        open_orders_snapshot_ok=True,
        fresh_positions_fn=lambda **kw: {"long_qty": "500", "short_qty": "0"},
        submit_hedge_fn=_submit_hedge,
        submit_tp_fn=_submit_tp,
    )
    assert hedge_calls == [_HEDGE_REF]
    assert tp_calls == 0
    assert out.get("reason") != "hedge_target_satisfied"
    assert int(out.get("actual_exchange_writes") or 0) >= 1


def test_reconcile_blocks_on_disk_identity_mismatch(stale_ledger_env):
    flat = _flat_session(trade_gen=1)
    flat["symbol"] = "BTCUSDT"
    out = reconcile_stale_worker_accounting_before_new_entry(
        flat,
        symbol=_SYM,
        live_setup_id=_SID,
        long_qty=Decimal("0"),
        short_qty=Decimal("0"),
        open_orders=[],
        executor=_HedgeOM(),
    )
    assert out.get("blocked") is True
    assert out.get("reason") == "session_identity_mismatch"


def test_reconcile_blocks_when_exchange_not_flat(stale_ledger_env):
    iso = stale_ledger_env
    engine = HlmWorkerEngine()
    engine._require_full = True
    entry_old = setup_order_link_id(_BASE, "live-entry", generation=1)
    _ingest_pair(engine, "stale-long", link=entry_old, side="Buy", qty="500", idx=1)
    st = engine.ensure_setup(_SYM, _BASE)
    st.recorded_trade_generation = 1
    engine._persist_fills(st)
    flat = _flat_session(trade_gen=1)
    save_real_session(flat, root=iso["real_exec"])
    om = _HedgeOM()
    om._long = "500"
    out = reconcile_stale_worker_accounting_before_new_entry(
        flat,
        symbol=_SYM,
        live_setup_id=_SID,
        long_qty=Decimal("500"),
        short_qty=Decimal("0"),
        open_orders=[],
        executor=om,
    )
    assert out.get("blocked") is True
    assert out.get("reason") == "position_not_flat"