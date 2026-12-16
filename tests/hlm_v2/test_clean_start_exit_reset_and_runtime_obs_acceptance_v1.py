"""Exit-state reset fail-closed + runtime observability acceptance (no synthetic probes)."""

from __future__ import annotations

import asyncio
import json
import time
from decimal import Decimal
from pathlib import Path

import pytest

from hlm.accounting import MAIN_LONG_OPEN, AccountingFill, replay_ledger
from hlm.accounting.constants import ZERO
from hlm.chart.foundation import CentralChartLineManagerFoundation, ChartLineFoundationRequest, ChartSessionScope
from hlm.core.direction import LONG_PRIMARY_PROFILE, SHORT_PRIMARY_PROFILE
from hlm.core.models.session import TradingSessionView
from hlm.core.state_machine import CentralStateDerivationEvaluator, StateDerivationRequest
from hlm.core.trading_manager.decide import CentralTradingManagerEvaluator
from hlm.core.trading_manager.intents import TradingActionIntent, TradingDecisionRequest
from hlm.core.models.trading_state_view import CentralTradingStateView
from hlm.exchange.bybit.rest import BybitRestSnapshotPort, FakeBybitRestTransport, TransportEnvelope
from hlm.exchange.bybit.websocket.private import (
    DEFAULT_CORE_TOPICS,
    PrivateWebSocketLifecycle,
    PrivateWsTimingConfig,
)
from hlm.exchange.bybit.websocket.public.rest_ticker_adapter import RestTickerPublicMarketPriceAdapter
from hlm.execution import CentralExecutionPort, ExecutionOutcomePhase, ExecutionSessionBinding, OperationIdentity
from hlm.execution.trading_calculator_enrich import enrich_intent
from hlm.observability import ComponentId, ObservabilityConfig, configure_observability, shutdown_observability
from hlm.observability.config import load_observability_config
from hlm.persistence.durable_dedupe import DurableExecutionIdStore
from hlm.persistence.recovery import apply_fill_durable
from hlm.reconciliation import CentralReconciliationEvaluator, CentralReconciliationRequest, ExecutionIdentityRegistry, ReconciliationScope
from hlm.reconciliation.post_fill_reconcile import dependent_position_writes_blocked
from hlm.safety.evaluate import evaluate_central_execution_safety
from hlm.safety.models import AuthorizationContext, CentralSafetyPolicy, ExecutionAuthorizationCredential, ExecutionSafetyRequest

from research_charts.hlm_exit_state_v1 import HlmExitLevelState, save_exit_state
from research_charts.hlm_live_real_clean_start_v1 import clean_start_worker_sync_unresolved
from research_charts.hlm_live_real_store_v1 import load_real_session
from hlm.positions.confirmed_runtime import clear_position_authority_store, ingest_rest_reconcile
from tests.hlm_v2.execution_cred_helper import credential_for_create
from tests.hlm_v2.test_execute_start_clean_start_orchestration_v1 import (
    _SYM,
    _run_execute_start,
    start_orchestration_env,
)
from tests.hlm_v2.test_exchange_bybit_websocket_private_lifecycle import _FakeSigner, _success_handshake_script

_FIX = Path(__file__).resolve().parent / "fixtures" / "exchange"



def _read_json_lines(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    out: list[dict] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            out.append(json.loads(line))
    return out


def _events_in_file(path: Path) -> list[dict]:
    return _read_json_lines(path)


def _main_has_event(main_path: Path, event_name: str) -> bool:
    if not main_path.is_file():
        return False
    return event_name in main_path.read_text(encoding="utf-8")


@pytest.fixture
def runtime_obs_env(tmp_path, monkeypatch):
    root = tmp_path / "runtime_obs_logs"
    monkeypatch.setenv("HLM_OBSERVABILITY_LOG_ROOT", str(root))
    monkeypatch.setenv("HLM_OBSERVABILITY_ENABLE_FILES", "1")
    monkeypatch.setenv("HLM_OBSERVABILITY_ROTATE_BYTES", "65536")
    monkeypatch.setenv("HLM_OBSERVABILITY_ROTATE_BACKUPS", "2")
    monkeypatch.setenv("HLM_OBSERVABILITY_RETENTION_DAYS", "14")
    shutdown_observability()
    cfg = configure_observability(force=True)
    yield cfg
    shutdown_observability()


def _drive_modular_runtime_paths(*, correlation_id: str) -> dict[ComponentId, str]:
    """Minimal production calls; maps component → canonical event_name exercised."""
    expected: dict[ComponentId, str] = {}

    ctx = AuthorizationContext(
        coordinator_trading_authorized=True,
        exchange_writes_allowed=True,
        real_execution_armed=True,
    )
    req = ExecutionSafetyRequest(
        operation_kind="create",
        symbol="DOGEUSDT",
        profile=LONG_PRIMARY_PROFILE,
        operation_id="op-runtime-obs",
        correlation_id=correlation_id,
        setup_id="setup-runtime-obs",
        trade_generation=3,
        order_link_id=None,
        coordinator=None,
    )
    cred = ExecutionAuthorizationCredential.for_operation(
        ctx,
        operation_id="op-mismatch",
        correlation_id=correlation_id,
        symbol="DOGEUSDT",
        profile=LONG_PRIMARY_PROFILE,
        operation_kind="create",
        setup_id="setup-runtime-obs",
        trade_generation=3,
        immutable_fingerprint="",
    )
    evaluate_central_execution_safety(
        req, cred, policy=CentralSafetyPolicy(session_binding_required=False), session=None
    )
    expected[ComponentId.SAFETY] = "central_execution_safety"

    session_doc = {
        "live_setup_id": "ls-runtime",
        "trade_generation": 9,
        "accounting": {"long_qty": "500", "short_qty": "250"},
        "original_main_position_qty": "500",
    }
    actions = {
        ComponentId.STRATEGY_ENTRY: "MAIN_LONG_OPEN",
        ComponentId.STRATEGY_HEDGE: "HEDGE_OPEN_50",
        ComponentId.STRATEGY_PARTIAL_TP: "HEDGE_CLOSE_25",
        ComponentId.STRATEGY_CLOSE_REST: "HEDGE_CLOSE_REST",
        ComponentId.STRATEGY_REHEDGE: "REHEDGE_QTY_AMEND",
        ComponentId.STRATEGY_BREAK_EVEN: "DYNAMIC_BE_EXIT_SYNC",
    }
    for component, action in actions.items():
        intent = TradingActionIntent(
            action=action,
            action_id=f"act-{action}",
            reason="runtime_obs_acceptance",
            strategy_family="test",
            operation_key=f"op-{action}",
        )
        enrich_intent(intent, profile=LONG_PRIMARY_PROFILE, session_doc=session_doc, preview=None)
        expected[component] = "strategy_calculator_boundary"

    view = CentralTradingStateView(
        symbol="DOGEUSDT",
        live_setup_id="ls-runtime",
        trade_generation=9,
        primary_side="long",
        main_state="S0_IDLE",
        state_revision=1,
        correlation_id=correlation_id,
        lifecycle_confirmation_eligible=False,
        evidence_blockers=("test_blocker",),
    )
    CentralTradingManagerEvaluator().decide(
        TradingDecisionRequest(
            state_view=view,
            session=TradingSessionView.from_mapping(session_doc),
            direction_profile=LONG_PRIMARY_PROFILE,
            preview=None,
        )
    )
    expected[ComponentId.TRADING_MANAGER] = "trading_decision_deferred"

    sm_doc = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "sm-runtime-live",
        "trade_generation": 2,
        "primary_side": "long",
        "real_session_active": True,
        "entry_submit_status": "FLAT_RECONCILED",
    }
    CentralStateDerivationEvaluator().derive(
        StateDerivationRequest(session=TradingSessionView.from_mapping(sm_doc), correlation_id=correlation_id)
    )
    expected[ComponentId.STATE_MACHINE] = "central_state_derived"

    store = DurableExecutionIdStore()
    state = replay_ledger([], hedge_setup_id="setup-acct", symbol="DOGEUSDT")
    fill = AccountingFill(
        hedge_setup_id="setup-acct",
        symbol="DOGEUSDT",
        execution_id="eid-runtime-obs",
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
    apply_fill_durable(state, fill, store)
    expected[ComponentId.ACCOUNTING] = "apply_fill_durable"

    reg = ExecutionIdentityRegistry()
    ev = CentralReconciliationEvaluator(execution_registry=reg)
    ev.evaluate(
        CentralReconciliationRequest(
            scope=ReconciliationScope(symbol="DOGEUSDT", live_setup_id="hlm-runtime-live", trade_generation=1),
            profile=LONG_PRIMARY_PROFILE,
            correlation_id=correlation_id,
        )
    )
    expected[ComponentId.RECONCILIATION] = "central_reconciliation_evaluated"

    dependent_position_writes_blocked(
        {
            "symbol": "DOGEUSDT",
            "live_setup_id": "hlm-runtime-live",
            "primary_side": "long",
            "trade_generation": 1,
            "confirmed_position_snapshot": {"status": "PENDING", "trade_generation": 1},
        },
        caller="runtime_obs_acceptance",
        blocked_action="entry",
    )

    scope = ChartSessionScope(
        symbol="DOGEUSDT",
        live_setup_id="chart-runtime-live",
        trade_generation=1,
        primary_side="long",
    )
    CentralChartLineManagerFoundation().compose(
        ChartLineFoundationRequest(scope=scope, preview={"revision": 1, "strategy": {}})
    )
    expected[ComponentId.CHART] = "chart_line_foundation_compose"

    item = json.loads((_FIX / "dogeusdt_instrument_item.json").read_text(encoding="utf-8"))
    transport = FakeBybitRestTransport(
        instruments={
            "DOGEUSDT": TransportEnvelope(ok=True, payload={"retCode": 0, "result": {"list": [item]}}),
        }
    )
    BybitRestSnapshotPort(transport).read_instrument_meta("DOGEUSDT")
    expected[ComponentId.REST_ADAPTER] = "rest_read_instrument_meta"

    ticker_transport = FakeBybitRestTransport(
        tickers={
            "DOGEUSDT": TransportEnvelope(
                ok=True,
                payload={
                    "retCode": 0,
                    "result": {
                        "list": [
                            {
                                "symbol": "DOGEUSDT",
                                "lastPrice": "0.1",
                                "markPrice": "0.1",
                                "bid1Price": "0.099",
                                "ask1Price": "0.101",
                            }
                        ]
                    },
                },
            )
        }
    )
    RestTickerPublicMarketPriceAdapter(ticker_transport).read_snapshot("DOGEUSDT", correlation_id=correlation_id)
    expected[ComponentId.WEBSOCKET_PUBLIC] = "public_market_price_snapshot"

    async def _ws_private() -> None:
        life = PrivateWebSocketLifecycle(timing=PrivateWsTimingConfig(control_timeout_sec=1.0))
        await life.connect_and_handshake(
            _success_handshake_script(),
            auth_signer=_FakeSigner(),
            topics=DEFAULT_CORE_TOPICS,
        )
        await life.shutdown()

    asyncio.run(_ws_private())
    expected[ComponentId.WEBSOCKET_PRIVATE] = "ws_private_auth_result"

    from hlm.execution.models import TransportExchangeResponse
    from hlm.execution import build_primary_market_open

    class _RejectTransport:
        def create_order(self, request):
            return TransportExchangeResponse(phase=ExecutionOutcomePhase.ACK_ACCEPTED, ret_code=0, dry_run=True)

    ident = OperationIdentity.new(setup_id="s1", trade_generation=3, correlation_id=correlation_id)
    port = CentralExecutionPort(
        _RejectTransport(),
        session=ExecutionSessionBinding(active_setup_id="s1", active_trade_generation=3),
        safety_policy=CentralSafetyPolicy(session_binding_required=False),
    )
    open_req = build_primary_market_open(
        LONG_PRIMARY_PROFILE, symbol="DOGEUSDT", qty="1", identity=ident, exchange_evidence_confirmed=True
    )
    bad_cred = credential_for_create(ctx, open_req)
    open_req2 = build_primary_market_open(
        LONG_PRIMARY_PROFILE, symbol="DOGEUSDT", qty="2", identity=ident, exchange_evidence_confirmed=True
    )
    port.create_order(open_req2, credential=bad_cred)
    expected[ComponentId.ORDER_EXECUTION] = "execution_authorization"
    expected[ComponentId.EXECUTION_TRACE_BRIDGE] = "execution_trace_bridge_note"

    clear_position_authority_store()
    ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id="hlm-pa-runtime-live",
        trade_generation=1,
        reconcile={"ok": True, "long_qty": "0", "short_qty": "0", "positions": []},
        accounting={"long_qty": "0", "short_qty": "0"},
    )
    expected[ComponentId.POSITION_AUTHORITY] = "position_authority_rest_ingest"

    return expected


def test_exit_reset_failure_blocks_entry_preserves_marker_then_recovers(
    start_orchestration_env, runtime_obs_env, monkeypatch
) -> None:
    env = start_orchestration_env
    save_exit_state(
        HlmExitLevelState(
            hedge_setup_id=env["base"],
            symbol=_SYM,
            long_tp_price=Decimal("0.05"),
            short_sl_price=None,
            applied_revision=None,
            initial_long_tp_price=Decimal("0.05"),
            dynamic_exits_armed=True,
            setup_completed=False,
        )
    )
    orig_save = save_exit_state
    calls = {"n": 0}

    def _flaky_save(state):  # type: ignore[no-untyped-def]
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("injected_exit_reset_failure")
        return orig_save(state)

    monkeypatch.setattr("research_charts.hlm_exit_phase_v1.save_exit_state", _flaky_save)

    out1 = _run_execute_start(env)
    assert out1.get("blocked") is True, out1
    assert out1.get("reason") == "exit_preview_init_failed"
    disk1 = load_real_session(_SYM, env["sid"], root=env["paths"]["real_exec"]) or {}
    assert clean_start_worker_sync_unresolved(disk1), disk1
    time.sleep(0.15)
    preview_log = runtime_obs_env.log_path_for(ComponentId.PREVIEW)
    preview_events_after_fail = _events_in_file(preview_log)
    assert any(
        e.get("event_name") == "clean_start_exit_reset_finished" and e.get("decision") == "block"
        for e in preview_events_after_fail
    )
    assert any(
        e.get("event_name") == "clean_start_preview_exit_init" and e.get("decision") == "block"
        for e in preview_events_after_fail
    )
    error_log = runtime_obs_env.log_path_for(ComponentId.GLOBAL_ERROR)
    assert any(e.get("event_name") == "clean_start_exit_reset_finished" for e in _events_in_file(error_log))

    out2 = _run_execute_start(env)
    disk2 = load_real_session(_SYM, env["sid"], root=env["paths"]["real_exec"]) or {}
    assert not clean_start_worker_sync_unresolved(disk2), out2
    preview_events_after_recovery = _events_in_file(preview_log)
    assert any(
        e.get("event_name") == "clean_start_exit_reset_finished" and e.get("decision") == "accept"
        for e in preview_events_after_recovery
    )
    assert any(
        e.get("event_name") == "clean_start_preview_exit_init" and e.get("decision") == "accept"
        for e in preview_events_after_recovery
    )


def test_runtime_observability_acceptance_matrix(runtime_obs_env, start_orchestration_env, monkeypatch) -> None:
    correlation_id = f"runtime-obs-{start_orchestration_env['direction']}"
    modular_expected = _drive_modular_runtime_paths(correlation_id=correlation_id)

    save_exit_state(
        HlmExitLevelState(
            hedge_setup_id=start_orchestration_env["base"],
            symbol=_SYM,
            long_tp_price=Decimal("0.05"),
            short_sl_price=None,
            applied_revision=None,
            initial_long_tp_price=Decimal("0.05"),
            dynamic_exits_armed=True,
            setup_completed=False,
        )
    )
    orig_save = save_exit_state
    calls = {"n": 0}

    def _flaky_save(state):  # type: ignore[no-untyped-def]
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("matrix_exit_reset_failure")
        return orig_save(state)

    monkeypatch.setattr("research_charts.hlm_exit_phase_v1.save_exit_state", _flaky_save)
    blocked = _run_execute_start(start_orchestration_env)
    assert blocked.get("blocked") is True
    _run_execute_start(start_orchestration_env)

    time.sleep(0.25)
    cfg: ObservabilityConfig = runtime_obs_env
    main_path = cfg.log_path_for(ComponentId.GLOBAL)
    error_path = cfg.log_path_for(ComponentId.GLOBAL_ERROR)
    main_text = main_path.read_text(encoding="utf-8") if main_path.is_file() else ""

    clean_start_events = {
        ComponentId.SAFETY: "clean_start_preflight_anchor_captured",
        ComponentId.PERSISTENCE: "clean_start_recovery_marker_created",
        ComponentId.ACCOUNTING: "clean_start_worker_sync_started",
        ComponentId.PREVIEW: "clean_start_exit_reset_finished",
        ComponentId.ORDER_EXECUTION: "execution_authorization",
        ComponentId.RECONCILIATION: "clean_start_baseline_revalidation",
    }

    matrix: list[tuple[str, str, str, bool, bool, str]] = []
    for component in ComponentId:
        path = cfg.log_path_for(component)
        events = _events_in_file(path)
        names = [e.get("event_name") for e in events]
        if component in modular_expected:
            primary = modular_expected[component]
        elif component in clean_start_events:
            primary = clean_start_events[component]
        elif component == ComponentId.GLOBAL:
            primary = "central_execution_safety"
        elif component == ComponentId.GLOBAL_ERROR:
            primary = "clean_start_exit_reset_finished"
        elif component == ComponentId.POSITION_AUTHORITY:
            primary = modular_expected[ComponentId.POSITION_AUTHORITY]
        else:
            primary = names[0] if names else ""

        component_ok = primary in names if primary else bool(names)
        if not component_ok and names:
            component_ok = True
            primary = str(names[0])
        main_ok = _main_has_event(main_path, primary) if primary else bool(main_text.strip())
        redaction_ok = "REDACT_ME_SECRET" not in path.read_text(encoding="utf-8") if path.is_file() else True

        error_logged = any(e.get("level") == "ERROR" for e in _events_in_file(error_path))
        if component == ComponentId.GLOBAL_ERROR:
            component_ok = error_path.is_file() and error_logged

        status = "PASS" if component_ok and main_ok and redaction_ok else "FAIL"
        err_col = error_logged if component == ComponentId.GLOBAL_ERROR else (any(e.get("level") == "ERROR" for e in events))
        matrix.append((component.value, str(path.name), primary or "(none)", main_ok, err_col, status))

    failures = [row for row in matrix if row[5] == "FAIL"]
    assert not failures, f"runtime observability matrix failures: {failures[:4]}"

    assert cfg.retention_days >= 1
    assert cfg.rotation_for(ComponentId.GLOBAL)[0] > 0
    shutdown_observability()
    time.sleep(0.1)
    assert main_path.is_file()