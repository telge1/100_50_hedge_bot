"""P6-WS OBS-B — authority, recovery, flat, coordinator, dedupe diagnostics."""

from __future__ import annotations

import json
from decimal import Decimal

import pytest

from research_charts.hlm_central_state_snapshot_v1 import S10_COMPLETED
from research_charts.hlm_direction_ws_contract_v1 import LONG_PRIMARY_WS, SHORT_PRIMARY_WS
from research_charts.hlm_execution_trace_obs_v1 import (
    DEDUPE_CASE_A,
    DEDUPE_CASE_B,
    DEDUPE_CASE_C,
    DEDUPE_CASE_D,
    classify_exec_dedupe_membership,
    emit_dedupe_membership,
    reset_obs_runtime_for_tests,
)
from research_charts.hlm_execution_trace_v1 import (
    bind_trace_context,
    central_trace_path,
    flush_execution_trace_for_tests,
    resolve_trace_dir,
    trace_order_confirmation_result,
)
from research_charts.hlm_live_flat_position_reconcile_v1 import assess_flat_release_eligibility
from research_charts.hlm_order_authority_v1 import clear_order_authority_store, ingest_ws_order_row
from research_charts.hlm_position_authority_integration_v1 import ws_position_hint_from_normalized_row
from research_charts.hlm_position_authority_v1 import clear_position_authority_store, ingest_position_hints
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_trade_coordinator_v1 import ACTION_HEDGE_OPEN_50, require_coordinator_write_authorization
from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine
from research_charts.hlm_ws_position_normalize_v1 import normalize_ws_position_row


@pytest.fixture
def env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_EXECUTION_TRACE_MODE", "FULL")
    monkeypatch.setenv("HLM_EXECUTION_TRACE_DIR", str(tmp_path / "trace"))
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "1")
    reset_obs_runtime_for_tests()
    clear_position_authority_store()
    clear_order_authority_store()
    yield tmp_path
    reset_obs_runtime_for_tests()
    clear_position_authority_store()
    clear_order_authority_store()


def _rows(symbol="DOGEUSDT", live_setup_id="obs-b-live") -> list[dict]:
    flush_execution_trace_for_tests()
    path = central_trace_path(symbol=symbol, live_setup_id=live_setup_id)
    fallback = resolve_trace_dir() / "hlm_e2e_execution_trace.jsonl"
    rows: list[dict] = []
    for p in (path, fallback):
        if p.is_file():
            rows.extend(json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip())
    return rows


def test_malformed_position_row_emits_parser_rejected(env):
    bind_trace_context(symbol="DOGEUSDT", live_setup_id="obs-b-live")
    engine = HlmWorkerEngine()
    engine.ingest_ws_message(
        {"topic": "position.linear", "id": "ex-bad", "data": [{"positionIdx": 1, "size": "1"}]}
    )
    reasons = [r["payload"].get("reason") for r in _rows() if r.get("event_type") == "message_processing_outcome"]
    assert "parser_rejected" in reasons


def test_stale_and_duplicate_filled_order_outcomes(env):
    bind_trace_context(symbol="DOGEUSDT", live_setup_id="obs-b-live")
    raw = {
        "symbol": "DOGEUSDT",
        "orderId": "ord-dup",
        "orderLinkId": "h:hlm-doge:live-entry:g1",
        "orderStatus": "Filled",
        "qty": "10",
        "cumExecQty": "10",
        "leavesQty": "0",
        "updatedTime": "1700000002000",
        "positionIdx": 1,
    }
    first = ingest_ws_order_row(raw)
    assert first.get("ok")
    dup = ingest_ws_order_row(raw)
    assert dup.get("duplicate_filled_message") is True
    stale = ingest_ws_order_row({**raw, "updatedTime": "1700000001000", "orderStatus": "New"})
    assert stale.get("skipped") == "stale_updated_time"
    rows = _rows()
    outcomes = [r["payload"].get("reason") for r in rows if r.get("event_type") == "message_processing_outcome"]
    assert "duplicate" in outcomes
    assert "stale" in outcomes
    decisions = [r for r in rows if r.get("event_type") == "order_authority_decision"]
    assert decisions


def test_both_physical_legs_traced_independently(env):
    bind_trace_context(symbol="DOGEUSDT", live_setup_id="obs-b-live")
    ingest_position_hints(
        symbol="DOGEUSDT",
        live_setup_id="obs-b-live",
        trade_generation=1,
        ws_position_hint=ws_position_hint_from_normalized_row(
            normalize_ws_position_row(
                {"symbol": "DOGEUSDT", "positionIdx": 1, "size": "100", "entryPrice": "0.05", "updatedTime": "1700000001000"}
            )
        ),
    )
    ingest_position_hints(
        symbol="DOGEUSDT",
        live_setup_id="obs-b-live",
        trade_generation=1,
        ws_position_hint=ws_position_hint_from_normalized_row(
            normalize_ws_position_row(
                {"symbol": "DOGEUSDT", "positionIdx": 2, "size": "50", "entryPrice": "0.06", "updatedTime": "1700000001000"}
            )
        ),
    )
    legs = [r for r in _rows() if r.get("event_type") == "position_authority_leg"]
    idxs = {r["payload"].get("physical_position_idx") for r in legs}
    assert 1 in idxs
    assert 2 in idxs


def test_dedupe_cases_a_b_c_d_and_5b_canonical_case_c_resolved(env):
    bind_trace_context(symbol="DOGEUSDT", live_setup_id="obs-b-live")
    assert classify_exec_dedupe_membership(marker_present=True, ledger_present=True) == DEDUPE_CASE_A
    assert classify_exec_dedupe_membership(marker_present=True, ledger_present=False) == DEDUPE_CASE_B
    assert classify_exec_dedupe_membership(marker_present=False, ledger_present=True) == DEDUPE_CASE_C
    assert classify_exec_dedupe_membership(marker_present=False, ledger_present=False) == DEDUPE_CASE_D
    emit_dedupe_membership(
        exec_id="case-c-1",
        marker_present=False,
        ledger_present=True,
        resolver="try_apply_ledger_seen_union",
        result="duplicate",
        resolved=True,
        extra={"canonical_5b_correction": True, "accounting_applied": False},
    )
    flush_execution_trace_for_tests()
    rows = [r for r in _rows() if r.get("event_type") == "exec_dedupe_membership"]
    assert rows
    payload = rows[-1]["payload"]
    assert payload["case"] == DEDUPE_CASE_C
    assert payload["resolved"] is True
    assert payload["result"] == "duplicate"
    assert payload["resolver"] == "try_apply_ledger_seen_union"


def test_blocked_flat_reconcile_emits_reason(env):
    bind_trace_context(symbol="DOGEUSDT", live_setup_id="obs-b-live")
    out = assess_flat_release_eligibility(
        session={"symbol": "DOGEUSDT", "live_setup_id": "obs-b-live", "trade_generation": 18, "real_session_active": True},
        exchange_snapshot={"ok": True, "positions_ok": True, "open_orders_ok": True, "long_qty": "10", "short_qty": "0"},
    )
    assert out.get("blocked") is True
    rows = [r for r in _rows() if r.get("event_type") == "flat_reconcile_decision"]
    assert rows
    assert rows[-1]["payload"]["decision"] == "blocked"
    assert rows[-1]["payload"]["reason"] == "position_not_flat"
    assert rows[-1]["payload"]["physical_long"]["qty_snapshot"] == "10"
    assert rows[-1]["payload"]["physical_short"]["qty_snapshot"] == "0"


def test_coordinator_denial_visible_in_normal(env, monkeypatch):
    monkeypatch.setenv("HLM_EXECUTION_TRACE_MODE", "NORMAL")
    bind_trace_context(symbol="DOGEUSDT", live_setup_id="obs-b-live")
    doc = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "obs-b-live",
        "trade_generation": 1,
        "real_session_active": True,
        "hlm_main_state": S10_COMPLETED,
        "accounting": {"long_qty": "0", "short_qty": "0"},
        "hedge_lifecycle_p1hfg": {},
        "order_map": {},
    }
    auth = require_coordinator_write_authorization(
        session_doc=doc,
        symbol="DOGEUSDT",
        live_setup_id="obs-b-live",
        action=ACTION_HEDGE_OPEN_50,
        accounting_long=Decimal("0"),
        accounting_short=Decimal("0"),
        open_orders=[],
    )
    assert auth.get("authorized") is False
    rows = _rows()
    gates = [r for r in rows if r.get("event_type") == "coordinator_write_gate"]
    assert gates
    assert gates[-1]["payload"]["authorized"] is False


def test_exchange_write_audit_does_not_treat_ack_as_fill(env):
    bind_trace_context(symbol="DOGEUSDT", live_setup_id="obs-b-live")
    trace_order_confirmation_result(
        operation="amend",
        symbol="DOGEUSDT",
        result={"price_confirmed": True, "order_id": "oid-1", "order_link_id": "link-1"},
        live_setup_id="obs-b-live",
    )
    audits = [r for r in _rows() if r.get("event_type") == "exchange_write_audit"]
    assert audits
    assert audits[-1]["payload"]["state"] == "exchange-confirmed"
    assert audits[-1]["payload"]["ack_is_not_fill"] is True


def test_long_and_short_primary_share_leg_contract():
    assert LONG_PRIMARY_WS.primary_position_idx == 1
    assert LONG_PRIMARY_WS.hedge_position_idx == 2
    assert SHORT_PRIMARY_WS.primary_position_idx == 2
    assert SHORT_PRIMARY_WS.hedge_position_idx == 1
    from research_charts.hlm_execution_trace_obs_v1 import strategy_role_for_idx

    assert strategy_role_for_idx({"trade_direction": "long"}, 1) == "primary"
    assert strategy_role_for_idx({"trade_direction": "short"}, 1) == "hedge"
    assert strategy_role_for_idx({"trade_direction": "short"}, 2) == "primary"


def test_recovery_timeline_emits_correlated_phases(env, monkeypatch):
    from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
    from research_charts.hlm_order_ownership_v1 import setup_order_link_id
    from research_charts.hlm_worker_execution_accounting_recovery_v1 import (
        clear_recovery_cooldown_for_tests,
        recover_owned_order_executions,
    )

    clear_recovery_cooldown_for_tests()
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    bind_trace_context(symbol="DOGEUSDT", live_setup_id="hlm-dogeusdt-baee881d-live")
    base = "hlm-dogeusdt-baee881d"
    link = setup_order_link_id(base, "live-entry", generation=52)
    sess = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-dogeusdt-baee881d-live",
        "trade_generation": 18,
        "entry_order_link_generation": 52,
        "real_session_active": True,
        "order_map": {LIVE_ENTRY_REF: {"order_link_id": link, "order_id": "ab2332a1-d14a-4ff8-a97e-9d309965803d"}},
    }
    from research_charts import hlm_setup_registry_v1 as reg_mod
    from research_charts.hlm_live_real_store_v1 import save_real_session

    reg_mod._save({"DOGEUSDT": base})
    save_real_session(sess)

    class _Om:
        def fetch_execution_list_result(self, **kwargs):
            return {"ok": True, "list": []}

    class _Exec:
        def _om_or_load(self):
            return _Om()

    obs = ingest_ws_order_row(
        {
            "symbol": "DOGEUSDT",
            "orderId": "ab2332a1-d14a-4ff8-a97e-9d309965803d",
            "orderLinkId": link,
            "orderStatus": "Filled",
            "cumExecQty": "500",
            "updatedTime": "1700000001000",
            "positionIdx": 1,
        }
    )["observation"]
    engine = HlmWorkerEngine()
    st = engine.ensure_setup("DOGEUSDT", base)
    recover_owned_order_executions(
        engine,
        st,
        symbol="DOGEUSDT",
        session_doc=sess,
        observation=obs,
        executor=_Exec(),
        ownership={"ownership": "owned"},
    )
    rows = _rows("DOGEUSDT", "hlm-dogeusdt-baee881d-live")
    phases = [r["payload"].get("phase") for r in rows if r.get("event_type") == "accounting_recovery_decision"]
    assert "recovery_trigger" in phases
    assert "deficit_assessed" in phases
    assert "rest_request_start" in phases
    assert any(p in ("recovery_failed", "recovery_completed", "recovery_completed_deficit_remains") for p in phases)
