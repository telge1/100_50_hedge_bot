"""P6-WS-3 — canonical REST execution recovery and three-topic accounting."""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))
sys.path.insert(0, str(DASHBOARD_ROOT.parent / "dashboard" / "research_charts" / "scripts"))

from research_charts.hlm_execution_merge_v1 import ExecutionMergeBook, apply_merged_to_ledger
from research_charts.hlm_fast_execution_v1 import classify_raw_execution
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_order_authority_v1 import clear_order_authority_store, ingest_ws_order_row
from research_charts.hlm_order_authority_integration_v1 import (
    apply_owned_order_to_session,
    ingest_ws_order_message_for_sessions,
    resolve_order_ownership,
)
from research_charts.hlm_order_ownership_v1 import setup_order_link_id
from research_charts.hlm_order_priority_wake_v1 import priority_wake_hint_from_order_result
from research_charts.hlm_position_authority_v1 import clear_position_authority_store
from research_charts.hlm_setup_ledger_v1 import replay_ledger
from research_charts.hlm_setup_actions_v1 import MAIN_LONG_OPEN
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine
from research_charts.hlm_worker_execution_accounting_recovery_v1 import (
    accounting_deficit_for_owned_order,
    clear_recovery_cooldown_for_tests,
    ledger_exec_qty_for_order,
    recover_owned_order_executions,
)
from research_charts.hlm_worker_ws_v1 import hlm_ws_topics

from hlm_p5_fake_exchange_v1 import P5IncidentFakeOM


@pytest.fixture
def env(tmp_path, monkeypatch):
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    worker_dir = iso["ud"] / "hlm_worker"
    worker_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("research_charts.hlm_worker_status_v1.worker_data_dir", lambda: worker_dir)
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    clear_position_authority_store()
    clear_order_authority_store()
    clear_recovery_cooldown_for_tests()
    yield iso
    clear_recovery_cooldown_for_tests()


def _tg18_session() -> dict:
    sid = "hlm-dogeusdt-baee881d-live"
    base = "hlm-dogeusdt-baee881d"
    link = setup_order_link_id(base, "live-entry", generation=52)
    return {
        "symbol": "DOGEUSDT",
        "live_setup_id": sid,
        "trade_generation": 18,
        "entry_order_link_generation": 52,
        "real_session_active": True,
        "order_map": {LIVE_ENTRY_REF: {"order_link_id": link, "order_id": "ab2332a1-d14a-4ff8-a97e-9d309965803d"}},
    }


def test_full_execution_ws_without_fast(env):
    seen: set[str] = set()
    raw = classify_raw_execution(
        {
            "symbol": "DOGEUSDT",
            "execId": "ex-full-1",
            "orderId": "oid-1",
            "orderLinkId": "h:x:y:g1",
            "side": "Buy",
            "execType": "Trade",
            "execQty": "100",
            "execPrice": "0.05",
            "execFee": "0.01",
            "feeCurrency": "USDT",
            "positionIdx": 1,
        },
        source="full",
        seen_exec_ids=seen,
    )
    book = ExecutionMergeBook()
    status, merged = book.ingest_raw_execution(raw)
    assert status == "applied"
    assert merged.full_seen and not merged.fast_seen
    state = replay_ledger([], hedge_setup_id="hlm-doge-test", symbol="DOGEUSDT", data_source="WORKER")
    out = apply_merged_to_ledger(book, merged, state=state, action=MAIN_LONG_OPEN, seen=set(), prefer_full=True)
    assert out == "applied"


def test_three_topic_subscription_default(env, monkeypatch):
    monkeypatch.setenv("HLM_WS_FAST_EXECUTION_ENABLED", "0")
    from importlib import reload
    import research_charts.hlm_worker_ws_v1 as ws_mod

    reload(ws_mod)
    assert ws_mod.hlm_ws_topics() == ("position.linear", "order.linear", "execution.linear")


def test_rest_then_delayed_full_ws_dedupes(env, monkeypatch):
    sess = _tg18_session()
    base = sess["live_setup_id"].replace("-live", "")
    from research_charts import hlm_setup_registry_v1 as reg_mod

    reg_mod._save({"DOGEUSDT": base})
    from research_charts.hlm_live_real_store_v1 import save_real_session

    save_real_session(sess)
    link = sess["order_map"][LIVE_ENTRY_REF]["order_link_id"]
    om = P5IncidentFakeOM()
    om.add_simulated_execution(
        {
            "symbol": "DOGEUSDT",
            "orderId": "ab2332a1-d14a-4ff8-a97e-9d309965803d",
            "orderLinkId": link,
            "execId": "dup-exec-1",
            "execType": "Trade",
            "execQty": "500",
            "execPrice": "0.04711",
            "execFee": "0.05",
            "feeCurrency": "USDT",
            "side": "Buy",
            "positionIdx": 1,
        }
    )

    class _Exec:
        def _om_or_load(self):
            return om

    order_row = {
        "symbol": "DOGEUSDT",
        "orderId": "ab2332a1-d14a-4ff8-a97e-9d309965803d",
        "orderLinkId": link,
        "orderStatus": "Filled",
        "cumExecQty": "500",
        "updatedTime": "1700000001000",
        "positionIdx": 1,
        "side": "Buy",
    }
    obs = ingest_ws_order_row(order_row)["observation"]
    own = resolve_order_ownership(obs, session_doc=sess)
    engine = HlmWorkerEngine()
    st = engine.ensure_setup("DOGEUSDT", base)
    recover_owned_order_executions(
        engine, st, symbol="DOGEUSDT", session_doc=sess, observation=obs, executor=_Exec(), ownership=own
    )
    ws_msg = {
        "topic": "execution.linear",
        "data": [
            {
                "symbol": "DOGEUSDT",
                "execId": "dup-exec-1",
                "orderId": "ab2332a1-d14a-4ff8-a97e-9d309965803d",
                "orderLinkId": link,
                "side": "Buy",
                "execType": "Trade",
                "execQty": "500",
                "execPrice": "0.04711",
                "execFee": "0.05",
                "feeCurrency": "USDT",
                "positionIdx": 1,
            }
        ],
    }
    engine.ingest_ws_message(ws_msg)
    assert ledger_exec_qty_for_order(st, "ab2332a1-d14a-4ff8-a97e-9d309965803d") == Decimal("500")
    assert st.accounting.long_qty == Decimal("500")


def test_accounting_deficit_detection(env):
    engine = HlmWorkerEngine()
    st = engine.ensure_setup("DOGEUSDT", "hlm-dogeusdt-baee881d")
    sess = _tg18_session()
    obs = ingest_ws_order_row(
        {
            "symbol": "DOGEUSDT",
            "orderId": "ab2332a1-d14a-4ff8-a97e-9d309965803d",
            "orderStatus": "Filled",
            "cumExecQty": "500",
            "updatedTime": "1700000001000",
        }
    )["observation"]
    d = accounting_deficit_for_owned_order(observation=obs, worker_state=st, session_doc=sess)
    assert d["needs_recovery"] is True
    assert Decimal(d["deficit_qty"]) == Decimal("500")


def test_tg18_rest_recovery_applies_once(env, monkeypatch):
    sess = _tg18_session()
    sid = sess["live_setup_id"]
    base = sid.replace("-live", "")
    from research_charts import hlm_setup_registry_v1 as reg_mod

    reg_mod._save({"DOGEUSDT": base})
    from research_charts.hlm_live_real_store_v1 import save_real_session

    save_real_session(sess)
    monkeypatch.setattr(
        "research_charts.hlm_autonomous_session_scan_v1.iter_owned_real_sessions",
        lambda **kw: [(sess["symbol"], sid, dict(sess))],
    )
    link = sess["order_map"][LIVE_ENTRY_REF]["order_link_id"]
    om = P5IncidentFakeOM()
    om.add_simulated_execution(
        {
            "symbol": "DOGEUSDT",
            "orderId": "ab2332a1-d14a-4ff8-a97e-9d309965803d",
            "orderLinkId": link,
            "execId": "tg18-exec-1",
            "execType": "Trade",
            "execQty": "500",
            "execPrice": "0.04711",
            "execFee": "0.05",
            "feeCurrency": "USDT",
            "side": "Buy",
            "positionIdx": 1,
        }
    )

    class _Exec:
        def _om_or_load(self):
            return om

    order_msg = {
        "topic": "order.linear",
        "data": [
            {
                "symbol": "DOGEUSDT",
                "orderId": "ab2332a1-d14a-4ff8-a97e-9d309965803d",
                "orderLinkId": link,
                "orderStatus": "Filled",
                "cumExecQty": "500",
                "updatedTime": "1700000001000",
                "positionIdx": 1,
                "side": "Buy",
            }
        ],
    }
    ingest_ws_order_message_for_sessions(order_msg)
    engine = HlmWorkerEngine()
    st = engine.ensure_setup("DOGEUSDT", base)
    obs = ingest_ws_order_row(order_msg["data"][0])["observation"]
    own = resolve_order_ownership(obs, session_doc=sess)
    rec = recover_owned_order_executions(
        engine,
        st,
        symbol="DOGEUSDT",
        session_doc=sess,
        observation=obs,
        executor=_Exec(),
        ownership=own,
    )
    assert rec.get("recovered") is True
    assert any(a.get("apply_status") == "applied" for a in rec.get("applied") or []), rec
    assert ledger_exec_qty_for_order(st, "ab2332a1-d14a-4ff8-a97e-9d309965803d") == Decimal("500")
    rec2 = recover_owned_order_executions(
        engine,
        st,
        symbol="DOGEUSDT",
        session_doc=sess,
        observation=obs,
        executor=_Exec(),
        ownership=own,
    )
    assert ledger_exec_qty_for_order(st, "ab2332a1-d14a-4ff8-a97e-9d309965803d") == Decimal("500")
    assert rec2.get("skipped") in ("ledger_complete", "recovery_cooldown", "recovery_inflight")


def test_order_filled_priority_wake_without_execution_ws(env):
    sess = _tg18_session()
    row = {
        "symbol": "DOGEUSDT",
        "ownership": "owned",
        "action": MAIN_LONG_OPEN,
        "observation": {
            "order_id": "ab2332",
            "order_status": "Filled",
            "cum_exec_qty": "500",
            "updated_time_ms": 1700000001000,
        },
        "lifecycle": {"is_filled": True, "cum_exec_qty": "500", "order_id": "ab2332"},
        "duplicate_filled_message": False,
    }
    hint = priority_wake_hint_from_order_result(row, session_doc=sess)
    assert hint is not None
    assert hint["source"] == "order_lifecycle_entry_filled"


def test_untriggered_no_wake(env):
    row = {
        "ownership": "owned",
        "lifecycle": {"is_untriggered": True, "order_status": "Untriggered", "cum_exec_qty": "0"},
        "observation": {},
    }
    assert priority_wake_hint_from_order_result(row, session_doc=_tg18_session()) is None