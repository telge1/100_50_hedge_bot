"""P6-WS-5B — durable ledger/dedupe restart boundary (CASE A–E)."""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))
sys.path.insert(0, str(DASHBOARD_ROOT.parent / "dashboard" / "research_charts" / "scripts"))

from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_real_store_v1 import save_real_session
from research_charts.hlm_order_ownership_v1 import setup_order_link_id
from research_charts.hlm_recovery_v1 import dedupe_path
from research_charts.hlm_setup_actions_v1 import HEDGE_OPEN_50, MAIN_LONG_OPEN
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine
from research_charts.hlm_worker_execution_accounting_recovery_v1 import (
    clear_recovery_cooldown_for_tests,
    recover_owned_order_executions,
)

from hlm_p5_fake_exchange_v1 import P5IncidentFakeOM


@pytest.fixture
def env(tmp_path, monkeypatch):
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    worker_dir = iso["ud"] / "hlm_worker"
    worker_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("research_charts.hlm_worker_status_v1.worker_data_dir", lambda: worker_dir)
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    base = f"hlm-dogeusdt-ws5b-{tmp_path.name[-8:]}"
    from research_charts import hlm_setup_registry_v1 as reg_mod

    reg_mod._save({"DOGEUSDT": base})
    clear_recovery_cooldown_for_tests()
    yield {"base": base, "worker_dir": worker_dir}
    clear_recovery_cooldown_for_tests()


def _persist_session_for_ingest(base: str, *, order_id: str, link: str, trade_generation: int = 18) -> None:
    sid = f"{base}-live"
    save_real_session(
        {
            "symbol": "DOGEUSDT",
            "live_setup_id": sid,
            "trade_generation": trade_generation,
            "entry_order_link_generation": 1,
            "real_session_active": True,
            "order_map": {LIVE_ENTRY_REF: {"order_id": order_id, "order_link_id": link}},
        }
    )


def _restart(engine: HlmWorkerEngine, symbol: str, setup: str):
    engine._setups.pop(f"{symbol.upper()}:{setup}", None)
    return engine.ensure_setup(symbol.upper(), setup)


def _long_entry_msg(*, exec_id: str, order_id: str, link: str, qty: str = "500") -> dict:
    return {
        "topic": "execution.linear",
        "data": [
            {
                "symbol": "DOGEUSDT",
                "execId": exec_id,
                "orderId": order_id,
                "orderLinkId": link,
                "execType": "Trade",
                "execQty": qty,
                "execPrice": "0.04711",
                "execFee": "0.05",
                "feeCurrency": "USDT",
                "side": "Buy",
                "positionIdx": 1,
            }
        ],
    }


def _short_hedge_msg(*, exec_id: str, order_id: str, link: str, qty: str = "250") -> dict:
    return {
        "topic": "execution.linear",
        "data": [
            {
                "symbol": "DOGEUSDT",
                "execId": exec_id,
                "orderId": order_id,
                "orderLinkId": link,
                "execType": "Trade",
                "execQty": qty,
                "execPrice": "0.048",
                "execFee": "0.02",
                "feeCurrency": "USDT",
                "side": "Sell",
                "positionIdx": 2,
            }
        ],
    }


def test_case_a_ledger_without_dedupe_file_ws_once_after_restart(env, monkeypatch):
    base = env["base"]
    link = setup_order_link_id(base, "live-entry", generation=1)
    _persist_session_for_ingest(base, order_id="oid-entry", link=link)
    engine = HlmWorkerEngine()
    st = engine.ensure_setup("DOGEUSDT", base)
    st.recorded_trade_generation = 18
    msg = _long_entry_msg(exec_id="exec-a1", order_id="oid-entry", link=link)
    rows = engine.ingest_ws_message(msg)
    assert rows and rows[0].get("applied") == "applied"
    assert st.accounting.long_qty == Decimal("500")
    engine._persist_fills(st)
    dp = dedupe_path(base)
    if dp.is_file():
        dp.unlink()
    st2 = _restart(engine, "DOGEUSDT", base)
    st2.recorded_trade_generation = 18
    assert st2.dedupe_store().seen("exec-a1")
    rows2 = engine.ingest_ws_message(msg)
    assert rows2[0].get("applied") == "duplicate"
    assert st2.accounting.long_qty == Decimal("500")
    assert st2.accounting.fees_paid == st.accounting.fees_paid


def test_case_a_simulate_dedupe_memory_empty_fill_seen_still_dedupes(env):
    base = env["base"]
    link = setup_order_link_id(base, "live-entry", generation=1)
    _persist_session_for_ingest(base, order_id="oid-entry-2", link=link)
    engine = HlmWorkerEngine()
    st = engine.ensure_setup("DOGEUSDT", base)
    st.recorded_trade_generation = 18
    msg = _long_entry_msg(exec_id="exec-a2", order_id="oid-entry-2", link=link)
    engine.ingest_ws_message(msg)
    engine._persist_fills(st)
    st2 = _restart(engine, "DOGEUSDT", base)
    st2.recorded_trade_generation = 18
    st2.dedupe._seen.clear()
    rows = engine.ingest_ws_message(msg)
    assert rows[0].get("applied") == "duplicate"
    assert st2.accounting.long_qty == Decimal("500")


def test_case_b_dedupe_without_fill_rest_recovery_once(env):
    from research_charts.hlm_order_authority_integration_v1 import resolve_order_ownership
    from research_charts.hlm_order_authority_v1 import ingest_ws_order_row

    base = env["base"]
    sid = f"{base}-live"
    link = setup_order_link_id(base, "live-entry", generation=1)
    sess = {
        "symbol": "DOGEUSDT",
        "live_setup_id": sid,
        "trade_generation": 18,
        "entry_order_link_generation": 1,
        "real_session_active": True,
        "order_map": {LIVE_ENTRY_REF: {"order_id": "oid-b", "order_link_id": link}},
    }
    save_real_session(sess)
    obs = ingest_ws_order_row(
        {
            "symbol": "DOGEUSDT",
            "orderId": "oid-b",
            "orderLinkId": link,
            "orderStatus": "Filled",
            "cumExecQty": "500",
            "updatedTime": "1",
        }
    )["observation"]
    om = P5IncidentFakeOM()
    om.add_simulated_execution(
        {
            "symbol": "DOGEUSDT",
            "orderId": "oid-b",
            "orderLinkId": link,
            "execId": "exec-b1",
            "execType": "Trade",
            "execQty": "500",
            "execPrice": "0.047",
            "execFee": "0.05",
            "feeCurrency": "USDT",
            "side": "Buy",
            "positionIdx": 1,
        }
    )

    class _Exec:
        def _om_or_load(self):
            return om

    engine = HlmWorkerEngine()
    st = engine.ensure_setup("DOGEUSDT", base)
    st.recorded_trade_generation = 18
    st.dedupe_store().mark("exec-b1")
    st.dedupe.save()
    own = resolve_order_ownership(obs, session_doc=sess)
    rec = recover_owned_order_executions(
        engine, st, symbol="DOGEUSDT", session_doc=sess, observation=obs, executor=_Exec(), ownership=own
    )
    assert st.accounting.long_qty == Decimal("500")
    assert any(a.get("apply_status") == "applied" for a in rec.get("applied") or []), rec
    engine._persist_fills(st)
    st2 = _restart(engine, "DOGEUSDT", base)
    st2.recorded_trade_generation = 18
    msg = _long_entry_msg(exec_id="exec-b1", order_id="oid-b", link=link)
    rows = engine.ingest_ws_message(msg)
    assert rows[0].get("applied") == "duplicate"
    assert st2.accounting.long_qty == Decimal("500")


def test_case_c_both_present_duplicate(env):
    base = env["base"]
    link = setup_order_link_id(base, "live-entry", generation=1)
    _persist_session_for_ingest(base, order_id="oid-c", link=link)
    engine = HlmWorkerEngine()
    st = engine.ensure_setup("DOGEUSDT", base)
    st.recorded_trade_generation = 18
    msg = _long_entry_msg(exec_id="exec-c1", order_id="oid-c", link=link)
    engine.ingest_ws_message(msg)
    engine._persist_fills(st)
    st2 = _restart(engine, "DOGEUSDT", base)
    st2.recorded_trade_generation = 18
    rows = engine.ingest_ws_message(msg)
    assert rows[0].get("applied") == "duplicate"


def test_case_d_new_execution_applied(env):
    base = env["base"]
    link = setup_order_link_id(base, "live-entry", generation=1)
    _persist_session_for_ingest(base, order_id="oid-d", link=link)
    engine = HlmWorkerEngine()
    st = engine.ensure_setup("DOGEUSDT", base)
    st.recorded_trade_generation = 18
    m1 = _long_entry_msg(exec_id="exec-d1", order_id="oid-d", link=link, qty="300")
    engine.ingest_ws_message(m1)
    m2 = _long_entry_msg(exec_id="exec-d2", order_id="oid-d", link=link, qty="200")
    rows = engine.ingest_ws_message(m2)
    assert rows[0].get("applied") == "applied"
    assert st.accounting.long_qty == Decimal("500")


def test_case_e_rest_then_ws_after_restart(env):
    from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
    from research_charts.hlm_live_real_store_v1 import save_real_session
    from research_charts.hlm_order_authority_integration_v1 import resolve_order_ownership
    from research_charts.hlm_order_authority_v1 import ingest_ws_order_row

    base = env["base"]
    sid = f"{base}-live"
    link = setup_order_link_id(base, "live-entry", generation=1)
    sess = {
        "symbol": "DOGEUSDT",
        "live_setup_id": sid,
        "trade_generation": 18,
        "entry_order_link_generation": 1,
        "real_session_active": True,
        "order_map": {LIVE_ENTRY_REF: {"order_id": "oid-e", "order_link_id": link}},
    }
    save_real_session(sess)
    obs = ingest_ws_order_row(
        {
            "symbol": "DOGEUSDT",
            "orderId": "oid-e",
            "orderLinkId": link,
            "orderStatus": "Filled",
            "cumExecQty": "500",
            "updatedTime": "1",
        }
    )["observation"]
    om = P5IncidentFakeOM()
    om.add_simulated_execution(
        {
            "symbol": "DOGEUSDT",
            "orderId": "oid-e",
            "orderLinkId": link,
            "execId": "exec-e1",
            "execType": "Trade",
            "execQty": "500",
            "execPrice": "0.047",
            "execFee": "0.05",
            "feeCurrency": "USDT",
            "side": "Buy",
            "positionIdx": 1,
        }
    )

    class _Exec:
        def _om_or_load(self):
            return om

    engine = HlmWorkerEngine()
    st = engine.ensure_setup("DOGEUSDT", base)
    st.recorded_trade_generation = 18
    own = resolve_order_ownership(obs, session_doc=sess)
    recover_owned_order_executions(
        engine, st, symbol="DOGEUSDT", session_doc=sess, observation=obs, executor=_Exec(), ownership=own
    )
    engine._persist_fills(st)
    st2 = _restart(engine, "DOGEUSDT", base)
    st2.recorded_trade_generation = 18
    msg = _long_entry_msg(exec_id="exec-e1", order_id="oid-e", link=link)
    rows = engine.ingest_ws_message(msg)
    assert rows[0].get("applied") == "duplicate"
    assert st2.accounting.long_qty == Decimal("500")
    assert st2.accounting.fees_paid == Decimal("0.05")


def test_physical_short_leg_idx2_hedge_fill_restart_dedupe(env):
    base = env["base"]
    hedge_link = setup_order_link_id(base, "hedge-open-50", generation=1)
    sid = f"{base}-live"
    save_real_session(
        {
            "symbol": "DOGEUSDT",
            "live_setup_id": sid,
            "trade_generation": 18,
            "entry_order_link_generation": 1,
            "real_session_active": True,
            "order_map": {
                "ll-hedge": {"order_id": "oid-hedge", "order_link_id": hedge_link, "hedge_action": "hedge_open_50"},
            },
            "hedge_lifecycle_p1hfg": {"hedge_state": "HEDGE_PENDING_TRIGGER", "hedge_order_id": "oid-hedge"},
        }
    )
    engine = HlmWorkerEngine()
    st = engine.ensure_setup("DOGEUSDT", base)
    st.recorded_trade_generation = 18
    msg = _short_hedge_msg(exec_id="exec-h1", order_id="oid-hedge", link=hedge_link)
    rows = engine.ingest_ws_message(msg)
    assert rows
    row = rows[0]
    assert row.get("applied") == "applied"
    assert st.accounting.short_qty == Decimal("250")
    engine._persist_fills(st)
    dp = dedupe_path(base)
    if dp.is_file():
        dp.unlink()
    st2 = _restart(engine, "DOGEUSDT", base)
    st2.recorded_trade_generation = 18
    rows2 = engine.ingest_ws_message(msg)
    assert rows2[0].get("applied") == "duplicate"
    assert st2.accounting.short_qty == Decimal("250")