"""Phase 5a.2 — observability audit fixes (routing, correlation, periodic retention)."""

from __future__ import annotations

import json
import os
import time
from decimal import Decimal
from pathlib import Path

import pytest

from hlm.core.direction.profile import LONG_PRIMARY_PROFILE
from hlm.core.trading_manager.intents import TradingActionIntent
from hlm.observability import (
    ComponentId,
    ObservabilityContext,
    configure_observability,
    observability_context_scope,
    shutdown_observability,
)
from hlm.observability.retention import (
    DiagnosticLogRetentionScheduler,
    retention_scheduler_active,
    retention_sweep_count,
    stop_diagnostic_log_retention_scheduler,
)
from hlm.persistence.recovery import apply_fill_durable
from hlm.persistence.durable_dedupe import DurableExecutionIdStore
from hlm.accounting import MAIN_LONG_OPEN, AccountingFill, replay_ledger
from hlm.accounting.constants import ZERO
from hlm.safety.evaluate import evaluate_central_execution_safety
from hlm.safety.models import CentralSafetyPolicy
from hlm.execution.trading_calculator_enrich import enrich_intent


def _read_json_lines(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    out: list[dict] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        out.append(json.loads(line))
    return out


def _wait_for(predicate, *, timeout_s: float = 5.0, step_s: float = 0.05) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        if predicate():
            return
        time.sleep(step_s)
    raise AssertionError("timeout waiting for condition")


@pytest.fixture
def obs_phase52(tmp_path, monkeypatch):
    monkeypatch.setenv("HLM_OBSERVABILITY_LOG_ROOT", str(tmp_path / "logs"))
    monkeypatch.setenv("HLM_OBSERVABILITY_ENABLE_FILES", "1")
    monkeypatch.setenv("HLM_OBSERVABILITY_ROTATE_BYTES", "65536")
    monkeypatch.setenv("HLM_OBSERVABILITY_ROTATE_BACKUPS", "2")
    monkeypatch.setenv("HLM_OBSERVABILITY_QUEUE_MAX", "64")
    monkeypatch.setenv("HLM_OBSERVABILITY_RETENTION_ENABLE", "1")
    monkeypatch.setenv("HLM_OBSERVABILITY_RETENTION_INTERVAL_SEC", "1")
    shutdown_observability()
    stop_diagnostic_log_retention_scheduler()
    cfg = configure_observability(force=True)
    yield cfg
    shutdown_observability()
    stop_diagnostic_log_retention_scheduler()


def test_retention_scheduler_runs_periodic_sweeps(tmp_path: Path):
    root = tmp_path / "logs"
    root.mkdir()
    allowed = frozenset({"hlm_app.log"})
    stale = root / "hlm_app.log.9"
    stale.write_text("old\n", encoding="utf-8")
    old = time.time() - (20 * 86400)
    os.utime(stale, (old, old))

    sched = DiagnosticLogRetentionScheduler(root, max_age_days=14, interval_sec=1.0)
    sched.start()
    try:
        _wait_for(lambda: sched.sweep_count >= 2, timeout_s=4.0)
    finally:
        sched.stop()
    assert not stale.is_file()


def test_bootstrap_starts_retention_scheduler(obs_phase52):
    assert retention_scheduler_active()
    _wait_for(lambda: retention_sweep_count() >= 1, timeout_s=4.0)


def test_safety_evaluation_routes_to_safety_log(obs_phase52):
    from hlm.safety.models import AuthorizationContext, ExecutionAuthorizationCredential, ExecutionSafetyRequest

    ctx = AuthorizationContext(
        coordinator_trading_authorized=True,
        exchange_writes_allowed=True,
        real_execution_armed=True,
    )
    req = ExecutionSafetyRequest(
        operation_kind="create",
        symbol="DOGEUSDT",
        profile=LONG_PRIMARY_PROFILE,
        operation_id="op-1",
        correlation_id="corr-safety-test",
        setup_id="setup-1",
        trade_generation=3,
        order_link_id=None,
        coordinator=None,
    )
    cred = ExecutionAuthorizationCredential.for_operation(
        ctx,
        operation_id="op-different",
        correlation_id="corr-safety-test",
        symbol="DOGEUSDT",
        profile=LONG_PRIMARY_PROFILE,
        operation_kind="create",
        setup_id="setup-1",
        trade_generation=3,
        immutable_fingerprint="",
    )
    evaluate_central_execution_safety(
        req,
        cred,
        policy=CentralSafetyPolicy(session_binding_required=False),
        session=None,
    )
    time.sleep(0.2)
    events = _read_json_lines(obs_phase52.log_path_for(ComponentId.SAFETY))
    names = [e.get("event_name") for e in events]
    assert "central_execution_safety" in names
    hit = next(e for e in events if e.get("event_name") == "central_execution_safety")
    assert hit.get("decision") == "rejected"
    ctx_block = hit.get("context") or {}
    assert ctx_block.get("correlation_id") == "corr-safety-test" or hit.get("inputs", {}).get("correlation_id")


def test_strategy_boundary_routes_to_component_log(obs_phase52):
    session = {
        "live_setup_id": "ls-1",
        "trade_generation": 9,
        "accounting": {"long_qty": "100", "short_qty": "50"},
        "original_main_position_qty": "100",
    }
    intent = TradingActionIntent(
        action="HEDGE_OPEN_50",
        action_id="hedge-open-test",
        reason="test",
        strategy_family="hedge",
        operation_key="op-hedge-open",
    )
    with observability_context_scope(ObservabilityContext(correlation_id="corr-strategy", trade_generation=9)):
        enrich_intent(intent, profile=LONG_PRIMARY_PROFILE, session_doc=session, preview=None)
    time.sleep(0.2)
    events = _read_json_lines(obs_phase52.log_path_for(ComponentId.STRATEGY_HEDGE))
    assert any(e.get("event_name") == "strategy_calculator_boundary" for e in events)
    hit = next(e for e in events if e.get("event_name") == "strategy_calculator_boundary")
    assert hit.get("context", {}).get("correlation_id") == "corr-strategy"
    assert hit.get("inputs", {}).get("trade_generation") == 9


def test_apply_fill_durable_accounting_log(obs_phase52):
    store = DurableExecutionIdStore()
    state = replay_ledger([], hedge_setup_id="setup-acct", symbol="DOGEUSDT")
    fill = AccountingFill(
        hedge_setup_id="setup-acct",
        symbol="DOGEUSDT",
        execution_id="eid-apply-1",
        order_id="oid-1",
        order_link_id=None,
        timestamp="2026-01-01T00:00:00Z",
        side="Buy",
        position_idx=1,
        action=MAIN_LONG_OPEN,
        qty=Decimal("1"),
        fill_price=Decimal("0.1"),
        fee=ZERO,
        fee_currency="USDT",
        data_source="TEST",
    )
    applied, marked = apply_fill_durable(state, fill, store)
    assert applied and marked
    time.sleep(0.2)
    events = _read_json_lines(obs_phase52.log_path_for(ComponentId.ACCOUNTING))
    assert any(e.get("event_name") == "apply_fill_durable" and e.get("decision") == "applied" for e in events)
    apply_fill_durable(state, fill, store)
    time.sleep(0.2)
    events2 = _read_json_lines(obs_phase52.log_path_for(ComponentId.ACCOUNTING))
    assert any(e.get("event_name") == "apply_fill_durable" and e.get("decision") == "duplicate" for e in events2)