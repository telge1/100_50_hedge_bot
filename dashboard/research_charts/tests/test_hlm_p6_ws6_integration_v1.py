"""P6-WS-6A — observability ported onto P6-WS-5B functional semantics."""

from __future__ import annotations

import json
import sys
from decimal import Decimal
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))
sys.path.insert(0, str(DASHBOARD_ROOT.parent / "dashboard" / "research_charts" / "scripts"))

from research_charts.hlm_execution_trace_obs_v1 import DEDUPE_CASE_A, DEDUPE_CASE_C, reset_obs_runtime_for_tests
from research_charts.hlm_execution_trace_v1 import (
    bind_trace_context,
    central_trace_path,
    flush_execution_trace_for_tests,
    resolve_trace_dir,
)
from research_charts.hlm_flat_accounting_recovery_v1 import (
    FLAT_ACCOUNTING_RECOVERY_PENDING_STATUS,
    maybe_finalize_flat_accounting_recovery_at_worker_tick,
)
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_entry_dedup_v1 import assess_entry_start_dedup
from research_charts.hlm_live_flat_position_reconcile_v1 import (
    FLAT_RECONCILE_STATUS,
    assess_flat_release_eligibility,
    reconcile_flat_position_lifecycle_session,
)
from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session
from research_charts.hlm_order_authority_v1 import clear_order_authority_store, ingest_ws_order_row
from research_charts.hlm_order_ownership_v1 import setup_order_link_id
from research_charts.hlm_position_authority_v1 import clear_position_authority_store, ingest_rest_reconcile
from research_charts.hlm_recovery_v1 import dedupe_path
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine
from research_charts.hlm_worker_execution_accounting_recovery_v1 import clear_recovery_cooldown_for_tests

from hlm_p5_fake_exchange_v1 import P5IncidentFakeOM


@pytest.fixture
def env(tmp_path, monkeypatch):
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    worker_dir = iso["ud"] / "hlm_worker"
    worker_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("research_charts.hlm_worker_status_v1.worker_data_dir", lambda: worker_dir)
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    monkeypatch.setenv("HLM_EXECUTION_TRACE_MODE", "FULL")
    monkeypatch.setenv("HLM_EXECUTION_TRACE_DIR", str(tmp_path / "trace"))
    reset_obs_runtime_for_tests()
    clear_position_authority_store()
    clear_order_authority_store()
    clear_recovery_cooldown_for_tests()
    base = f"hlm-dogeusdt-ws6-{tmp_path.name[-8:]}"
    from research_charts import hlm_setup_registry_v1 as reg_mod

    reg_mod._save({"DOGEUSDT": base})
    yield {"base": base, "worker_dir": worker_dir, "tmp": tmp_path}
    clear_recovery_cooldown_for_tests()
    reset_obs_runtime_for_tests()
    clear_position_authority_store()
    clear_order_authority_store()


def _rows(live_setup_id: str) -> list[dict]:
    flush_execution_trace_for_tests()
    path = central_trace_path(symbol="DOGEUSDT", live_setup_id=live_setup_id)
    fallback = resolve_trace_dir() / "hlm_e2e_execution_trace.jsonl"
    rows: list[dict] = []
    for p in (path, fallback):
        if p.is_file():
            rows.extend(json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip())
    return rows


def _dedupe_rows(live_setup_id: str, *, exec_id: str | None = None) -> list[dict]:
    out = []
    for row in _rows(live_setup_id):
        if row.get("event_type") != "exec_dedupe_membership":
            continue
        payload = row.get("payload") or {}
        if exec_id and payload.get("exec_id") != exec_id:
            continue
        out.append(payload)
    return out


def _persist_session(base: str, *, order_id: str, link: str) -> None:
    save_real_session(
        {
            "symbol": "DOGEUSDT",
            "live_setup_id": f"{base}-live",
            "trade_generation": 18,
            "entry_order_link_generation": 1,
            "real_session_active": True,
            "order_map": {LIVE_ENTRY_REF: {"order_id": order_id, "order_link_id": link}},
        }
    )


def _restart(engine: HlmWorkerEngine, symbol: str, setup: str):
    engine._setups.pop(f"{symbol.upper()}:{setup}", None)
    return engine.ensure_setup(symbol.upper(), setup)


def _long_msg(*, exec_id: str, order_id: str, link: str, qty: str = "500") -> dict:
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


def _short_msg(*, exec_id: str, order_id: str, link: str, qty: str = "250") -> dict:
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


def _flat_snap():
    return {
        "ok": True,
        "long_qty": 0.0,
        "short_qty": 0.0,
        "open_orders_total": 0,
        "entry_open_matches": 0,
        "positions_ok": True,
        "open_orders_ok": True,
    }


def test_case_c_restart_hydrate_resolves_and_qty_fee_once_idx1(env):
    base = env["base"]
    link = setup_order_link_id(base, "live-entry", generation=1)
    _persist_session(base, order_id="oid-c-long", link=link)
    bind_trace_context(symbol="DOGEUSDT", live_setup_id=f"{base}-live")
    engine = HlmWorkerEngine()
    st = engine.ensure_setup("DOGEUSDT", base)
    st.recorded_trade_generation = 18
    msg = _long_msg(exec_id="exec-c-long", order_id="oid-c-long", link=link)
    rows = engine.ingest_ws_message(msg)
    assert rows[0].get("applied") == "applied"
    fees_once = st.accounting.fees_paid
    engine._persist_fills(st)
    dp = dedupe_path(base)
    if dp.is_file():
        dp.unlink()
    st2 = _restart(engine, "DOGEUSDT", base)
    st2.recorded_trade_generation = 18
    assert st2.dedupe_store().seen("exec-c-long")
    hydrate = [
        p
        for p in _dedupe_rows(f"{base}-live", exec_id="exec-c-long")
        if p.get("resolver") == "load_fills_hydrate_from_ledger"
    ]
    assert hydrate
    assert hydrate[-1]["resolved"] is True
    assert hydrate[-1]["pre_hydrate_case_c"] is True
    assert hydrate[-1]["case"] == DEDUPE_CASE_A
    rows2 = engine.ingest_ws_message(msg)
    assert rows2[0].get("applied") == "duplicate"
    assert st2.accounting.long_qty == Decimal("500")
    assert st2.accounting.fees_paid == fees_once
    apply_rows = [
        p
        for p in _dedupe_rows(f"{base}-live", exec_id="exec-c-long")
        if p.get("resolver") == "try_apply_marker_short_circuit"
    ]
    assert apply_rows
    assert apply_rows[-1]["result"] == "duplicate"
    assert apply_rows[-1]["accounting_applied"] is False


def test_case_c_restart_hydrate_resolves_qty_fee_once_idx2(env):
    base = env["base"]
    hedge_link = setup_order_link_id(base, "hedge-open-50", generation=1)
    save_real_session(
        {
            "symbol": "DOGEUSDT",
            "live_setup_id": f"{base}-live",
            "trade_generation": 18,
            "entry_order_link_generation": 1,
            "real_session_active": True,
            "order_map": {
                "ll-hedge": {"order_id": "oid-hedge-c", "order_link_id": hedge_link, "hedge_action": "hedge_open_50"},
            },
            "hedge_lifecycle_p1hfg": {"hedge_state": "HEDGE_PENDING_TRIGGER", "hedge_order_id": "oid-hedge-c"},
        }
    )
    bind_trace_context(symbol="DOGEUSDT", live_setup_id=f"{base}-live")
    engine = HlmWorkerEngine()
    st = engine.ensure_setup("DOGEUSDT", base)
    st.recorded_trade_generation = 18
    msg = _short_msg(exec_id="exec-c-short", order_id="oid-hedge-c", link=hedge_link)
    rows = engine.ingest_ws_message(msg)
    assert rows[0].get("applied") == "applied"
    fees_once = st.accounting.fees_paid
    engine._persist_fills(st)
    dp = dedupe_path(base)
    if dp.is_file():
        dp.unlink()
    st2 = _restart(engine, "DOGEUSDT", base)
    st2.recorded_trade_generation = 18
    hydrate = [
        p
        for p in _dedupe_rows(f"{base}-live", exec_id="exec-c-short")
        if p.get("resolver") == "load_fills_hydrate_from_ledger"
    ]
    assert hydrate
    assert hydrate[-1]["resolved"] is True
    rows2 = engine.ingest_ws_message(msg)
    assert rows2[0].get("applied") == "duplicate"
    assert st2.accounting.short_qty == Decimal("250")
    assert st2.accounting.fees_paid == fees_once


def test_in_memory_ledger_seen_union_reports_resolved_case_c(env):
    base = env["base"]
    link = setup_order_link_id(base, "live-entry", generation=1)
    _persist_session(base, order_id="oid-c-mem", link=link)
    bind_trace_context(symbol="DOGEUSDT", live_setup_id=f"{base}-live")
    engine = HlmWorkerEngine()
    st = engine.ensure_setup("DOGEUSDT", base)
    st.recorded_trade_generation = 18
    msg = _long_msg(exec_id="exec-c-mem", order_id="oid-c-mem", link=link)
    engine.ingest_ws_message(msg)
    engine._persist_fills(st)
    st2 = _restart(engine, "DOGEUSDT", base)
    st2.recorded_trade_generation = 18
    st2.dedupe._seen.clear()
    rows = engine.ingest_ws_message(msg)
    assert rows[0].get("applied") == "duplicate"
    assert st2.accounting.long_qty == Decimal("500")
    union = [
        p
        for p in _dedupe_rows(f"{base}-live", exec_id="exec-c-mem")
        if p.get("resolver") == "try_apply_ledger_seen_union"
    ]
    assert union
    assert union[-1]["case"] == DEDUPE_CASE_C
    assert union[-1]["resolved"] is True
    assert union[-1]["result"] == "duplicate"
    assert union[-1]["accounting_applied"] is False


def test_flat_eligibility_wrapper_forwards_worker_state(env):
    base = env["base"]
    sess = {
        "symbol": "DOGEUSDT",
        "live_setup_id": f"{base}-live",
        "trade_generation": 18,
        "real_session_active": True,
        "order_map": {LIVE_ENTRY_REF: {"order_id": "oid-el", "order_link_id": "link-el"}},
    }
    engine = HlmWorkerEngine()
    st = engine.ensure_setup("DOGEUSDT", base)
    st.recorded_trade_generation = 18
    out = assess_flat_release_eligibility(
        session=sess,
        exchange_snapshot=_flat_snap(),
        worker_state=st,
    )
    assert "accounting_deficits" in out or "blocked" in out or "eligible" in out or "ok" in out


def test_two_phase_retirement_lifecycle_traced_and_start_blocked(env):
    base = env["base"]
    sid = f"{base}-live"
    link = setup_order_link_id(base, "live-entry", generation=1)
    sess = {
        "symbol": "DOGEUSDT",
        "live_setup_id": sid,
        "trade_generation": 18,
        "entry_order_link_generation": 1,
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "order_map": {LIVE_ENTRY_REF: {"order_id": "oid-ws6-flat", "order_link_id": link}},
    }
    save_real_session(sess)
    ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id=sid,
        trade_generation=18,
        reconcile={"ok": True, "positions": {"long": [], "short": []}, "positions_read": {"ok": True}},
    )
    ingest_ws_order_row(
        {
            "symbol": "DOGEUSDT",
            "orderId": "oid-ws6-flat",
            "orderLinkId": link,
            "orderStatus": "Filled",
            "cumExecQty": "500",
            "updatedTime": "1700000001000",
        }
    )
    bind_trace_context(symbol="DOGEUSDT", live_setup_id=sid)
    engine = HlmWorkerEngine()
    st = engine.ensure_setup("DOGEUSDT", base)
    st.recorded_trade_generation = 18
    tg_before = sess["trade_generation"]
    out = reconcile_flat_position_lifecycle_session(
        symbol="DOGEUSDT",
        live_setup_id=sid,
        session=sess,
        exchange_snapshot=_flat_snap(),
        worker_state=st,
        worker_accounting={"long_qty": "0", "short_qty": "0"},
    )
    assert out.get("released")
    assert out.get("accounting_recovery_pending")
    assert sess["trade_generation"] == tg_before
    assert LIVE_ENTRY_REF in sess["order_map"]
    assert sess["entry_submit_status"] == FLAT_ACCOUNTING_RECOVERY_PENDING_STATUS
    pending_rows = [
        (r.get("payload") or {})
        for r in _rows(sid)
        if r.get("event_type") == "flat_accounting_lifecycle"
        and (r.get("payload") or {}).get("phase") == "accounting_recovery_pending"
    ]
    assert pending_rows
    assert pending_rows[-1]["trade_generation_retained"] == 18
    assert pending_rows[-1]["generation_advanced"] is False
    block = assess_entry_start_dedup(sess, setup_id=base, open_orders=[])
    assert block.get("blocked")
    assert block.get("reason") == "accounting_recovery_pending"
    start_rows = [
        (r.get("payload") or {})
        for r in _rows(sid)
        if r.get("event_type") == "flat_accounting_lifecycle"
        and (r.get("payload") or {}).get("phase") == "start_blocked"
    ]
    assert start_rows
    om = P5IncidentFakeOM()
    om.add_simulated_execution(
        {
            "symbol": "DOGEUSDT",
            "orderId": "oid-ws6-flat",
            "orderLinkId": link,
            "execId": "ws6-exec-1",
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

    sess = load_real_session("DOGEUSDT", sid) or sess
    fin = maybe_finalize_flat_accounting_recovery_at_worker_tick(
        symbol="DOGEUSDT",
        live_setup_id=sid,
        executor=_Exec(),
        session_doc=sess,
    )
    assert fin and fin.get("finalized")
    assert fin.get("entry_submit_status") == FLAT_RECONCILE_STATUS
    phases = [
        (r.get("payload") or {}).get("phase")
        for r in _rows(sid)
        if r.get("event_type") == "flat_accounting_lifecycle"
    ]
    assert "recovery_attempt" in phases
    assert "final_retirement" in phases
    sess = load_real_session("DOGEUSDT", sid) or sess
    assert sess["trade_generation"] == 19
