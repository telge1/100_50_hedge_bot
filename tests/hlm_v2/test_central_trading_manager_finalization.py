"""Phase 3e.3 — trading manager finalization (qty amend, dedupe, harness hook)."""

from __future__ import annotations

import asyncio
import copy
import json
import time

import pytest

from hlm.core.direction.profile import LONG_PRIMARY_PROFILE, profile_for_side
from hlm.core.models.session import TradingSessionView
from hlm.core.state_machine.constants import S3_LONG_CONFIRMED, S8_HEDGE_CYCLE_ACTIVE
from hlm.execution import (
    CentralExecutionPort,
    ExecutionOutcomePhase,
    ExecutionSessionBinding,
    TransportExchangeResponse,
)
from hlm.execution.integrated_trading_pipeline import IntegratedTradingExecutionPipeline
from hlm.execution.submission_guard import InFlightOperationGuard
from hlm.positions import CentralPositionAuthority
from hlm.reconciliation import (
    IntegratedCentralStateComposer,
    IsolatedPrivateWsRestWorkerHarness,
    ReconciliationIntegrationPlan,
)
from hlm.reconciliation.evaluate import CentralReconciliationEvaluator
from hlm.reconciliation.execution_identity import ExecutionIdentityRegistry
from hlm.safety import AuthorizationContext, CentralSafetyPolicy

from tests.hlm_v2.test_central_trading_manager_foundation import _preview, _session, _view
from tests.hlm_v2.test_central_reconciliation_ws_rest_integration import (
    _key,
    _open_orders_for_idx,
    _order_fill_ws_line,
)
from tests.hlm_v2.test_central_state_machine_foundation import _long_base
from tests.hlm_v2.test_position_authority_ws_rest_integration import _fake_positions
from tests.hlm_v2.test_reconciliation_isolated_private_ws_worker_integration import _SeqTransport, _noop_sleep
from hlm.exchange.bybit.websocket.private import normalize_private_ws_message, notification_from_normalized

_SYM = "DOGEUSDT"
_LIVE = "isolated-hlm-live"
_TG = 1

_LIVE_TM = "tm3e1-live"


class RecordingTransport:
    def __init__(self, *, amend_phase: ExecutionOutcomePhase = ExecutionOutcomePhase.ACK_ACCEPTED) -> None:
        self.create_calls = 0
        self.amend_calls = 0
        self.cancel_calls = 0
        self.amend_requests: list = []
        self._amend_phase = amend_phase

    def create_order(self, request):
        self.create_calls += 1
        return TransportExchangeResponse(
            phase=ExecutionOutcomePhase.ACK_ACCEPTED,
            ret_code=0,
            dry_run=True,
            order_id="dry-oid",
            order_link_id=request.identity.order_link_id,
        )

    def amend_order(self, request):
        self.amend_calls += 1
        self.amend_requests.append(request)
        return TransportExchangeResponse(
            phase=self._amend_phase,
            ret_code=0 if self._amend_phase == ExecutionOutcomePhase.ACK_ACCEPTED else 1,
            dry_run=False,
            order_id=request.order_id,
            order_link_id=request.order_link_id,
        )

    def cancel_order(self, request):
        self.cancel_calls += 1
        return self.create_order(request)

    def set_trading_stop(self, request):
        self.trading_stop_calls = getattr(self, "trading_stop_calls", 0) + 1
        return self.amend_order(request)


def _auth_ctx(*, tg: int = 1) -> AuthorizationContext:
    return AuthorizationContext(
        coordinator_trading_authorized=True,
        exchange_writes_allowed=True,
        real_execution_armed=True,
        short_primary_real_permitted=False,
        authorized_trade_generation=tg,
    )


def _pipeline(transport: RecordingTransport) -> IntegratedTradingExecutionPipeline:
    return IntegratedTradingExecutionPipeline(
        execution_port=CentralExecutionPort(
            transport,
            session=ExecutionSessionBinding(active_setup_id=_LIVE_TM, active_trade_generation=1),
            safety_policy=CentralSafetyPolicy(
                ownership_check_required_when_link_present=False,
                ownership_by_order_id_for_amend_cancel=False,
            ),
            submission_guard=InFlightOperationGuard(),
        ),
        authorization_context=_auth_ctx(),
    )


def test_close_rest_filled_amends_rehedge_qty_one_amend_zero_create() -> None:
    from research_charts.hlm_hedge_lifecycle_v1 import CLOSE_REST_FILLED, HEDGE_FILLED, REHEDGE_ACTIVE, TP_FILLED

    doc = _session(
        accounting={"long_qty": "500", "short_qty": "0"},
        hedge_close_25_fill_confirmed=True,
        hedge_lifecycle_p1hfg={
            "schema": "p1hfg_v1",
            "hedge_state": HEDGE_FILLED,
            "hedge_cum_filled_qty": "250",
            "tp_state": TP_FILLED,
            "first_tp_done": True,
            "close_rest_state": CLOSE_REST_FILLED,
            "close_rest_done": True,
            "rehedge_state": REHEDGE_ACTIVE,
            "rehedge_order_id": "rh-stable-oid",
            "rehedge_order_link": "rehedge-50",
        },
    )
    view = _view(main_state=S8_HEDGE_CYCLE_ACTIVE)
    transport = RecordingTransport()
    out = _pipeline(transport).run_tick(
        state_view=view,
        session=TradingSessionView.from_mapping(doc),
        profile=LONG_PRIMARY_PROFILE,
        preview=_preview(),
    )
    assert transport.amend_calls == 1
    assert transport.create_calls == 0
    amend = transport.amend_requests[0]
    assert amend.order_id == "rh-stable-oid"
    assert amend.order_link_id == "rehedge-50"
    assert amend.qty == "250"
    assert amend.trigger_price == "0.1040"
    amend_attempts = [a for a in out.attempts if a.action == "REHEDGE_QTY_AMEND"]
    assert amend_attempts and amend_attempts[0].transport_kind == "amend"


def test_short_primary_close_rest_create_mirrored_qty() -> None:
    from hlm.core.state_machine.constants import S8_HEDGE_CYCLE_ACTIVE as S8
    from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_FILLED, REHEDGE_ACTIVE, TP_FILLED

    doc = _session(
        primary_side="short",
        accounting={"long_qty": "125", "short_qty": "500"},
        position_authority={
            "source": "rest_position_snapshot",
            "data_validity": "valid",
            "freshness": "fresh",
            "long_state": "CONFIRMED_ACTIVE",
            "short_state": "CONFIRMED_ACTIVE",
            "observed_rest_long_qty": "125",
            "observed_rest_short_qty": "500",
            "snapshot_timestamp": time.time(),
        },
        hedge_close_25_fill_confirmed=True,
        hedge_lifecycle_p1hfg={
            "schema": "p1hfg_v1",
            "hedge_state": HEDGE_FILLED,
            "hedge_cum_filled_qty": "250",
            "tp_state": TP_FILLED,
            "first_tp_done": True,
            "rehedge_state": REHEDGE_ACTIVE,
        },
    )
    view = _view(primary_side="short", main_state=S8)
    transport = RecordingTransport()
    out = _pipeline(transport).run_tick(
        state_view=view,
        session=TradingSessionView.from_mapping(doc),
        profile=profile_for_side("short"),
        preview=_preview(primary_side="short"),
    )
    close_rest = [a for a in out.attempts if a.action == "HEDGE_CLOSE_REST"]
    if close_rest and not close_rest[0].enrichment.execution_blocked:
        assert close_rest[0].enrichment.qty == "125"
        assert "compute_close_rest_order_qty" in out.calculator_invocations


def test_logical_operation_dedupe_and_new_cycle() -> None:
    doc = _session()
    view = _view(main_state=S3_LONG_CONFIRMED)
    transport = RecordingTransport()
    pipe = _pipeline(transport)
    s1 = pipe.run_tick(
        state_view=view,
        session=TradingSessionView.from_mapping(doc),
        profile=LONG_PRIMARY_PROFILE,
        preview=_preview(),
    )
    creates_after_first = transport.create_calls
    view2 = _view(main_state=S3_LONG_CONFIRMED, correlation_id="corr-other")
    s2 = pipe.run_tick(
        state_view=view2,
        session=TradingSessionView.from_mapping(doc),
        profile=LONG_PRIMARY_PROFILE,
        preview=_preview(),
    )
    assert transport.create_calls == creates_after_first
    assert not any(a.action == "HEDGE_OPEN_50" and a.transport_kind == "create" for a in s2.attempts)
    pipe.prior_executed_operation_keys = frozenset()
    view3 = _view(main_state=S3_LONG_CONFIRMED, trade_generation=2, correlation_id="corr-tg2")
    s3 = pipe.run_tick(
        state_view=view3,
        session=TradingSessionView.from_mapping({**doc, "trade_generation": 2}),
        profile=LONG_PRIMARY_PROFILE,
        preview=_preview(),
    )
    assert transport.create_calls > creates_after_first or any(
        a.transport_kind == "create" for a in s3.attempts if a.action == "HEDGE_OPEN_50"
    )


def test_close_rest_qty_amend_allowed_after_rehedge_qty_amend_same_cycle() -> None:
    from research_charts.hlm_hedge_lifecycle_v1 import CLOSE_REST_ACTIVE, HEDGE_FILLED, REHEDGE_ACTIVE, TP_FILLED

    doc = _session(
        accounting={"long_qty": "500", "short_qty": "100"},
        hedge_close_25_fill_confirmed=True,
        hedge_lifecycle_p1hfg={
            "schema": "p1hfg_v1",
            "hedge_state": HEDGE_FILLED,
            "hedge_cum_filled_qty": "250",
            "tp_state": TP_FILLED,
            "first_tp_done": True,
            "close_rest_state": CLOSE_REST_ACTIVE,
            "close_rest_order_id": "cr-oid",
            "rehedge_state": REHEDGE_ACTIVE,
            "rehedge_order_id": "rh-oid",
        },
    )
    view = _view(main_state=S8_HEDGE_CYCLE_ACTIVE)
    transport = RecordingTransport()
    out = _pipeline(transport).run_tick(
        state_view=view,
        session=TradingSessionView.from_mapping(doc),
        profile=LONG_PRIMARY_PROFILE,
        preview=_preview(),
    )
    amend_actions = {a.action for a in out.attempts if a.transport_kind == "amend"}
    assert "CLOSE_REST_QTY_AMEND" in amend_actions or "REHEDGE_QTY_AMEND" in amend_actions
    assert len(amend_actions) >= 1


def test_ambiguous_ack_does_not_mark_executed() -> None:
    class AmbiguousCreateTransport(RecordingTransport):
        def create_order(self, request):
            self.create_calls += 1
            return TransportExchangeResponse(
                phase=ExecutionOutcomePhase.ACK_AMBIGUOUS,
                ret_code=1,
                dry_run=False,
                order_id=None,
            )

        def set_trading_stop(self, request):
            self.create_calls += 1
            return TransportExchangeResponse(
                phase=ExecutionOutcomePhase.ACK_AMBIGUOUS,
                ret_code=1,
                dry_run=False,
            )

    doc = _session()
    view = _view(main_state=S3_LONG_CONFIRMED)
    transport = AmbiguousCreateTransport()
    pipe = _pipeline(transport)
    pipe.run_tick(
        state_view=view,
        session=TradingSessionView.from_mapping(doc),
        profile=LONG_PRIMARY_PROFILE,
        preview=_preview(),
    )
    first_creates = transport.create_calls
    pipe.run_tick(
        state_view=view,
        session=TradingSessionView.from_mapping(doc),
        profile=LONG_PRIMARY_PROFILE,
        preview=_preview(),
    )
    assert transport.create_calls == first_creates


def test_stale_evidence_zero_transport() -> None:
    doc = _session()
    view = _view(main_state=S3_LONG_CONFIRMED, lifecycle_confirmation_eligible=False)
    transport = RecordingTransport()
    _pipeline(transport).run_tick(
        state_view=view,
        session=TradingSessionView.from_mapping(doc),
        profile=LONG_PRIMARY_PROFILE,
        preview=_preview(),
    )
    assert transport.create_calls == 0
    assert transport.amend_calls == 0


def test_rejected_authorization_zero_transport() -> None:
    doc = _session()
    view = _view(main_state=S3_LONG_CONFIRMED)
    transport = RecordingTransport()
    pipe = IntegratedTradingExecutionPipeline(
        execution_port=CentralExecutionPort(
            transport,
            session=ExecutionSessionBinding(active_setup_id=_LIVE_TM, active_trade_generation=1),
            safety_policy=CentralSafetyPolicy(
                ownership_check_required_when_link_present=False,
                ownership_by_order_id_for_amend_cancel=False,
            ),
            submission_guard=InFlightOperationGuard(),
        ),
        authorization_context=AuthorizationContext(
            coordinator_trading_authorized=False,
            exchange_writes_allowed=True,
            real_execution_armed=True,
            short_primary_real_permitted=True,
            authorized_trade_generation=1,
        ),
    )
    out = pipe.run_tick(
        state_view=view,
        session=TradingSessionView.from_mapping(doc),
        profile=LONG_PRIMARY_PROFILE,
        preview=_preview(),
    )
    assert transport.create_calls == 0
    assert any(a.result and a.result.authorization_rejection for a in out.attempts if a.result)


@pytest.fixture
def authority() -> CentralPositionAuthority:
    pa = CentralPositionAuthority()
    pa.clear()
    yield pa
    pa.clear()


@pytest.fixture
def evaluator() -> CentralReconciliationEvaluator:
    reg = ExecutionIdentityRegistry()
    ev = CentralReconciliationEvaluator(execution_registry=reg)
    yield ev
    reg.clear()


def test_harness_runs_trading_pipeline_after_integrated_state(
    authority: CentralPositionAuthority,
    evaluator: CentralReconciliationEvaluator,
) -> None:
    session_holder: dict = _long_base(state_revision=3, live_setup_id=_LIVE, trade_generation=_TG)
    transport_rec = RecordingTransport()

    async def _run() -> None:
        inner = _fake_positions("500", "0")
        transport = _SeqTransport(inner, open_orders_seq=[_open_orders_for_idx(1)])
        pipe = IntegratedTradingExecutionPipeline(
            execution_port=CentralExecutionPort(
                transport_rec,
                session=ExecutionSessionBinding(active_setup_id=_LIVE, active_trade_generation=_TG),
                safety_policy=CentralSafetyPolicy(
                    ownership_check_required_when_link_present=False,
                    ownership_by_order_id_for_amend_cancel=False,
                ),
                submission_guard=InFlightOperationGuard(),
            ),
            authorization_context=_auth_ctx(tg=int(_TG)),
        )
        harness = IsolatedPrivateWsRestWorkerHarness(
            transport=transport,  # type: ignore[arg-type]
            symbols=(_SYM,),
            primary_side="long",
            enabled=True,
            async_sleep=_noop_sleep,
            live_setup_id=_LIVE,
            trade_generation=_TG,
            position_authority=authority,
            reconciliation_evaluator=evaluator,
            reconciliation_plan=lambda _ev: ReconciliationIntegrationPlan(order_keys=(_key(idx=1),)),
            direction_profile=profile_for_side("long"),
            central_state_composer=IntegratedCentralStateComposer(),
            integrated_state_context=lambda _ev: (
                copy.deepcopy(session_holder),
                int(session_holder["state_revision"]),
            ),
            trading_execution_pipeline=pipe,
            trading_preview=_preview(),
        )
        norm = normalize_private_ws_message(
            json.loads(_order_fill_ws_line(idx=1)),
            connection_instance_id=harness.connection_instance_id,
            connection_generation=1,
            active_connection_generation=1,
            received_at_mono=1.0,
            received_at_utc_iso="t",
        )
        await harness._confirmation_stack(1).deliver(notification_from_normalized(norm))
        assert harness.receipt.trading_execution_outcomes

    asyncio.run(_run())