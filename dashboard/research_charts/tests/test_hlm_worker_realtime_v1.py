"""HLM-D worker — local realtime accounting tests (no live WS)."""

from __future__ import annotations

import json
from decimal import Decimal

import pytest

from research_charts.hlm_order_ownership_v1 import setup_order_link_id
from research_charts.hlm_setup_actions_v1 import HEDGE_OPEN_50, MAIN_LONG_OPEN
from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine
from research_charts.hlm_worker_guard_v1 import HlmWorkerWriteForbidden, assert_worker_orders_disabled
from research_charts.hlm_worker_ownership_v1 import classify_event_ownership
from research_charts.hlm_worker_runtime_v1 import worker_singleton_lock
from research_charts.hlm_worker_status_v1 import load_worker_status, save_worker_status, status_path


@pytest.fixture
def worker_env(monkeypatch, tmp_path):
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_DEV_USER_DATA_DIR", str(tmp_path / "ud"))
    monkeypatch.setenv("HLM_DEV_POOLS_ROOT", str(tmp_path / "pools"))
    (tmp_path / "pools").mkdir()
    import research_charts.hlm_setup_registry_v1 as reg

    reg._registry_path = lambda: tmp_path / "ud" / "hlm_symbol_setups.json"
    (tmp_path / "ud").mkdir(parents=True, exist_ok=True)
    (tmp_path / "ud" / "hlm_symbol_setups.json").write_text(
        json.dumps({"DOGEUSDT": "hlm-doge-test"}), encoding="utf-8"
    )
    return tmp_path


def _fast_msg(exec_id: str, *, link: str, qty="100", price="0.06"):
    return {
        "topic": "execution.fast.linear",
        "data": [
            {
                "symbol": "DOGEUSDT",
                "execId": exec_id,
                "orderId": f"o-{exec_id}",
                "orderLinkId": link,
                "side": "Sell",
                "execQty": qty,
                "execPrice": price,
                "execType": "Trade",
                "execTime": "1700000000001",
            }
        ],
    }


def _full_msg(exec_id: str, *, link: str, fee="0.01", idx=2):
    return {
        "topic": "execution.linear",
        "data": [
            {
                "symbol": "DOGEUSDT",
                "execId": exec_id,
                "orderId": f"o-{exec_id}",
                "orderLinkId": link,
                "side": "Sell",
                "execQty": "100",
                "execPrice": "0.06",
                "execType": "Trade",
                "execTime": "1700000000001",
                "positionIdx": idx,
                "execFee": fee,
                "feeCurrency": "USDT",
            }
        ],
    }


def test_order_writes_forbidden(monkeypatch):
    monkeypatch.delenv("HLM_WORKER_ALLOW_ORDER_WRITES", raising=False)
    assert_worker_orders_disabled()
    monkeypatch.setenv("HLM_WORKER_ALLOW_ORDER_WRITES", "1")
    with pytest.raises(HlmWorkerWriteForbidden):
        assert_worker_orders_disabled()


def test_fast_then_full_apply(worker_env):
    engine = HlmWorkerEngine()
    engine._require_full = True
    link = setup_order_link_id("hlm-doge-test", "hedge-open-50")
    engine.ingest_ws_message(_fast_msg("e1", link=link))
    engine.ingest_ws_message(_full_msg("e1", link=link))
    st = engine.ensure_setup("DOGEUSDT", "hlm-doge-test")
    assert st.accounting is not None
    assert st.accounting.short_qty == Decimal("100")


def test_full_then_fast(worker_env):
    engine = HlmWorkerEngine()
    link = setup_order_link_id("hlm-doge-test", "hedge-open-50")
    engine.ingest_ws_message(_full_msg("e2", link=link))
    engine.ingest_ws_message(_fast_msg("e2", link=link))
    st = engine.ensure_setup("DOGEUSDT", "hlm-doge-test")
    assert st.accounting.short_qty == Decimal("100")


def test_duplicate_exec_id(worker_env):
    engine = HlmWorkerEngine()
    link = setup_order_link_id("hlm-doge-test", "hedge-open-50")
    engine.ingest_ws_message(_full_msg("e3", link=link))
    engine.ingest_ws_message(_full_msg("e3", link=link))
    st = engine.ensure_setup("DOGEUSDT", "hlm-doge-test")
    assert st.accounting.fill_count == 1


def test_multi_item_message(worker_env):
    engine = HlmWorkerEngine()
    link1 = setup_order_link_id("hlm-doge-test", "hedge-open-50")
    link2 = setup_order_link_id("hlm-doge-test", "main-long-open")
    msg = {
        "topic": "execution.linear",
        "data": [
            _full_msg("e4a", link=link1, idx=2)["data"][0],
            _full_msg("e4b", link=link2, idx=1)["data"][0],
        ],
    }
    msg["data"][1]["side"] = "Buy"
    engine.ingest_ws_message(msg)
    st = engine.ensure_setup("DOGEUSDT", "hlm-doge-test")
    assert st.accounting.fill_count == 2


def test_foreign_order_quarantine(worker_env):
    owner = classify_event_ownership(
        order_link_id="mlb-sync-foreign",
        symbol="DOGEUSDT",
        active_setups={"DOGEUSDT": "hlm-doge-test"},
    )
    assert owner["ownership"] == "quarantine"


def test_restart_recovery_persistence(worker_env):
    engine = HlmWorkerEngine()
    link = setup_order_link_id("hlm-doge-test", "hedge-open-50")
    engine.ingest_ws_message(_full_msg("e5", link=link))
    engine2 = HlmWorkerEngine()
    st2 = engine2.ensure_setup("DOGEUSDT", "hlm-doge-test")
    assert st2.accounting.fill_count == 1
    engine2.ingest_ws_message(_full_msg("e5", link=link))
    assert st2.accounting.fill_count == 1


def test_double_worker_lock(worker_env):
    with worker_singleton_lock():
        with pytest.raises(RuntimeError, match="already running"):
            with worker_singleton_lock():
                pass


def test_be_after_hedge_fill(worker_env):
    engine = HlmWorkerEngine()
    link_long = setup_order_link_id("hlm-doge-test", "main-long-open")
    link_hedge = setup_order_link_id("hlm-doge-test", "hedge-open-50")
    engine.ingest_ws_message(_full_msg("e6l", link=link_long, idx=1))
    engine.ingest_ws_message(_full_msg("e6h", link=link_hedge, idx=2))
    snap = load_worker_status()
    acct = (snap.get("accounting_state") or {}).get("DOGEUSDT") or {}
    assert acct.get("combined_be") is not None


def test_worker_status_saved(worker_env):
    save_worker_status({"worker_online": True, "ws": {"connected": True}})
    s = load_worker_status()
    assert s.get("worker_online") is True
    assert status_path().is_file()