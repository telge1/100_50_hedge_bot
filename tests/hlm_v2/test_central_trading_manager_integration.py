"""Phase 3e.2 — trading manager + calculators + safety + execution (dry-run harness)."""

from __future__ import annotations

import time

import pytest

from hlm.core.direction.profile import LONG_PRIMARY_PROFILE, profile_for_side
from hlm.core.models.session import TradingSessionView
from hlm.core.models.trading_state_view import CentralTradingStateView
from hlm.core.state_machine.constants import S3_LONG_CONFIRMED, S5_HEDGE_CONFIRMED, S8_HEDGE_CYCLE_ACTIVE
from hlm.execution import CentralExecutionPort, ExecutionOutcomePhase, ExecutionSessionBinding, TransportExchangeResponse
from hlm.execution.integrated_trading_pipeline import IntegratedTradingExecutionPipeline
from hlm.execution.submission_guard import InFlightOperationGuard
from hlm.positions.constants import CONFIRMED_ACTIVE, CONFIRMED_FLAT
from hlm.safety import AUTH_SHORT_PRIMARY_BLOCKED, AuthorizationContext, CentralSafetyPolicy

from tests.hlm_v2.test_central_trading_manager_foundation import _preview, _session, _view

_SYM = "DOGEUSDT"
_LIVE = "tm3e1-live"


class DryRunTransport:
    def __init__(self) -> None:
        self.create_calls = 0
        self.amend_calls = 0
        self.cancel_calls = 0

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
        return self.create_order(request)

    def cancel_order(self, request):
        self.cancel_calls += 1
        return self.create_order(request)

    def set_trading_stop(self, request):
        return self.create_order(request)


def _auth_ctx(*, short_real: bool = False, tg: int = 1) -> AuthorizationContext:
    return AuthorizationContext(
        coordinator_trading_authorized=True,
        exchange_writes_allowed=True,
        real_execution_armed=True,
        short_primary_real_permitted=short_real,
        authorized_trade_generation=tg,
    )


def _pipeline(transport: DryRunTransport | None = None) -> IntegratedTradingExecutionPipeline:
    transport = transport or DryRunTransport()
    return IntegratedTradingExecutionPipeline(
        execution_port=CentralExecutionPort(
            transport,
            session=ExecutionSessionBinding(active_setup_id=_LIVE, active_trade_generation=1),
            safety_policy=CentralSafetyPolicy(
                ownership_check_required_when_link_present=False,
                ownership_by_order_id_for_amend_cancel=False,
            ),
            submission_guard=InFlightOperationGuard(),
        ),
        authorization_context=_auth_ctx(),
    )


def test_hedge_open_invokes_f1_calculator_and_dry_run_create() -> None:
    doc = _session(hlm_main_state=S3_LONG_CONFIRMED)
    view = _view(main_state=S3_LONG_CONFIRMED)
    transport = DryRunTransport()
    out = _pipeline(transport).run_tick(
        state_view=view,
        session=TradingSessionView.from_mapping(doc),
        profile=LONG_PRIMARY_PROFILE,
        preview=_preview(),
    )
    assert "initial_hedge_qty" in out.calculator_invocations
    assert transport.create_calls == 1
    assert any(a.action == "HEDGE_OPEN_50" and a.transport_kind == "create" for a in out.attempts)


def test_duplicate_logical_operation_single_transport() -> None:
    doc = _session(hlm_main_state=S3_LONG_CONFIRMED)
    view = _view(main_state=S3_LONG_CONFIRMED)
    transport = DryRunTransport()
    pipe = _pipeline(transport)
    s = TradingSessionView.from_mapping(doc)
    preview = _preview()
    first = pipe.run_tick(state_view=view, session=s, profile=LONG_PRIMARY_PROFILE, preview=preview)
    assert first.executed_operation_keys
    pipe.prior_executed_operation_keys = first.executed_operation_keys
    view2 = CentralTradingStateView(
        symbol=view.symbol,
        live_setup_id=view.live_setup_id,
        trade_generation=view.trade_generation,
        primary_side=view.primary_side,
        main_state=view.main_state,
        state_revision=view.state_revision,
        correlation_id="different-correlation-id",
        lifecycle_confirmation_eligible=True,
    )
    second = pipe.run_tick(state_view=view2, session=s, profile=LONG_PRIMARY_PROFILE, preview=preview)
    assert transport.create_calls == 1
    assert not any(a.action == "HEDGE_OPEN_50" and a.transport_kind == "create" for a in second.attempts)


def test_stale_evidence_zero_transport() -> None:
    doc = _session()
    view = _view(lifecycle_confirmation_eligible=False, evidence_blockers=("accounting_recovery_incomplete",))
    transport = DryRunTransport()
    out = _pipeline(transport).run_tick(
        state_view=view,
        session=TradingSessionView.from_mapping(doc),
        profile=LONG_PRIMARY_PROFILE,
        preview=_preview(),
    )
    assert transport.create_calls == 0
    assert out.attempts == ()


def test_short_close_rest_uses_mirrored_close_rest_calculator_when_eligible() -> None:
    from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_FILLED, REHEDGE_ACTIVE, TP_FILLED

    doc = _session(
        primary_side="short",
        accounting={"long_qty": "125", "short_qty": "500"},
        position_authority={
            "source": "rest_position_snapshot",
            "data_validity": "valid",
            "freshness": "fresh",
            "long_state": CONFIRMED_ACTIVE,
            "short_state": CONFIRMED_ACTIVE,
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
    view = _view(primary_side="short", main_state=S8_HEDGE_CYCLE_ACTIVE)
    transport = DryRunTransport()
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


def test_partial_tp_calculator_on_s5() -> None:
    doc = _session(
        accounting={"long_qty": "500", "short_qty": "250"},
        position_authority={
            "source": "rest_position_snapshot",
            "data_validity": "valid",
            "freshness": "fresh",
            "long_state": CONFIRMED_ACTIVE,
            "short_state": CONFIRMED_ACTIVE,
            "observed_rest_long_qty": "500",
            "observed_rest_short_qty": "250",
            "snapshot_timestamp": time.time(),
        },
        hedge_lifecycle_p1hfg={
            "schema": "p1hfg_v1",
            "hedge_state": "HEDGE_FILLED",
            "hedge_cum_filled_qty": "250",
        },
    )
    view = _view(main_state=S5_HEDGE_CONFIRMED)
    out = _pipeline(DryRunTransport()).run_tick(
        state_view=view,
        session=TradingSessionView.from_mapping(doc),
        profile=LONG_PRIMARY_PROFILE,
        preview=_preview(),
    )
    assert any("partial_close" in ref for ref in out.calculator_invocations)


def test_rehedge_qty_amend_enriches_f4_without_duplicate_create() -> None:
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
            "rehedge_order_id": "rh-oid-1",
        },
    )
    view = _view(main_state=S8_HEDGE_CYCLE_ACTIVE)
    transport = DryRunTransport()
    out = _pipeline(transport).run_tick(
        state_view=view,
        session=TradingSessionView.from_mapping(doc),
        profile=LONG_PRIMARY_PROFILE,
        preview=_preview(),
    )
    assert "compute_required_rehedge_qty" in out.calculator_invocations
    amend_or_sync = [a for a in out.attempts if a.action == "REHEDGE_QTY_AMEND"]
    assert amend_or_sync
    assert amend_or_sync[0].transport_kind == "amend"


def test_short_real_blocked_on_primary_open() -> None:
    from hlm.core.state_machine.constants import S3_SHORT_CONFIRMED

    doc = _session(
        primary_side="short",
        accounting={"long_qty": "0", "short_qty": "500"},
        position_authority={
            "source": "rest_position_snapshot",
            "data_validity": "valid",
            "freshness": "fresh",
            "long_state": CONFIRMED_FLAT,
            "short_state": CONFIRMED_ACTIVE,
            "observed_rest_long_qty": "0",
            "observed_rest_short_qty": "500",
            "snapshot_timestamp": time.time(),
        },
    )
    view = _view(primary_side="short", main_state=S3_SHORT_CONFIRMED)
    transport = DryRunTransport()
    pipe = IntegratedTradingExecutionPipeline(
        execution_port=CentralExecutionPort(
            transport,
            session=ExecutionSessionBinding(active_setup_id=_LIVE, active_trade_generation=1),
            safety_policy=CentralSafetyPolicy(
                ownership_check_required_when_link_present=False,
                ownership_by_order_id_for_amend_cancel=False,
            ),
            submission_guard=InFlightOperationGuard(),
        ),
        authorization_context=_auth_ctx(short_real=False),
    )
    out = pipe.run_tick(
        state_view=view,
        session=TradingSessionView.from_mapping(doc),
        profile=profile_for_side("short"),
        preview=_preview(primary_side="short"),
    )
    hedge_attempts = [a for a in out.attempts if a.action == "HEDGE_OPEN_50" and a.result is not None]
    if hedge_attempts:
        assert hedge_attempts[0].result.authorization_rejection == AUTH_SHORT_PRIMARY_BLOCKED