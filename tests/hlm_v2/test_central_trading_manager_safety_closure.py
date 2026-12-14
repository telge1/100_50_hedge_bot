"""Phase 3e.4 — ambiguous ack safety, multi-cycle keys, execution mappings."""

from __future__ import annotations

import time

import pytest

from hlm.core.direction.profile import LONG_PRIMARY_PROFILE, SHORT_PRIMARY_PROFILE, profile_for_side
from hlm.core.models.session import TradingSessionView
from hlm.core.state_machine.constants import S3_LONG_CONFIRMED, S4_HEDGE_PENDING, S5_HEDGE_CONFIRMED, S7_PARTIAL_TP_COMPLETE
from hlm.execution import (
    CentralExecutionPort,
    ExecutionOutcomePhase,
    ExecutionSessionBinding,
    TransportExchangeResponse,
)
from hlm.execution.integrated_trading_pipeline import IntegratedTradingExecutionPipeline
from hlm.execution.submission_guard import InFlightOperationGuard
from hlm.safety import AUTH_AMBIGUOUS_BLOCKS_RESUBMIT, AuthorizationContext, CentralSafetyPolicy

from tests.hlm_v2.test_central_trading_manager_foundation import _preview, _session, _view

_LIVE = "tm3e1-live"


class CountingTransport:
    def __init__(self, *, phase: ExecutionOutcomePhase = ExecutionOutcomePhase.ACK_ACCEPTED) -> None:
        self.create_calls = 0
        self.amend_calls = 0
        self.cancel_calls = 0
        self.trading_stop_calls = 0
        self._phase = phase

    def create_order(self, request):
        self.create_calls += 1
        return TransportExchangeResponse(
            phase=self._phase,
            ret_code=0 if self._phase == ExecutionOutcomePhase.ACK_ACCEPTED else 1,
            dry_run=self._phase == ExecutionOutcomePhase.ACK_ACCEPTED,
            order_id="oid-1",
        )

    def amend_order(self, request):
        self.amend_calls += 1
        return TransportExchangeResponse(
            phase=self._phase,
            ret_code=0 if self._phase == ExecutionOutcomePhase.ACK_ACCEPTED else 1,
            dry_run=False,
            order_id=request.order_id,
        )

    def cancel_order(self, request):
        self.cancel_calls += 1
        return TransportExchangeResponse(
            phase=self._phase,
            ret_code=0 if self._phase == ExecutionOutcomePhase.ACK_ACCEPTED else 1,
            dry_run=False,
            order_id=request.order_id or "cancel-1",
        )

    def set_trading_stop(self, request):
        self.trading_stop_calls += 1
        return TransportExchangeResponse(
            phase=self._phase,
            ret_code=0 if self._phase == ExecutionOutcomePhase.ACK_ACCEPTED else 1,
            dry_run=self._phase == ExecutionOutcomePhase.ACK_ACCEPTED,
            endpoint="/v5/position/trading-stop",
        )


def _auth() -> AuthorizationContext:
    return AuthorizationContext(
        coordinator_trading_authorized=True,
        exchange_writes_allowed=True,
        real_execution_armed=True,
        short_primary_real_permitted=False,
        authorized_trade_generation=1,
    )


def _pipe(transport: CountingTransport) -> IntegratedTradingExecutionPipeline:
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
        authorization_context=_auth(),
    )


@pytest.mark.parametrize("kind", ["create", "amend", "cancel"])
def test_ambiguous_ack_blocks_resubmit_zero_duplicate_transport(kind: str) -> None:
    transport = CountingTransport(phase=ExecutionOutcomePhase.ACK_AMBIGUOUS)
    pipe = _pipe(transport)

    if kind == "create":
        doc = _session()
        view = _view(main_state=S3_LONG_CONFIRMED)
        preview = _preview()
    elif kind == "amend":
        doc = _session(
            order_map={"hedge-50": {"order_id": "hedge-oid"}},
            hedge_lifecycle_p1hfg={
                "schema": "p1hfg_v1",
                "hedge_state": "HEDGE_PENDING_TRIGGER",
                "hedge_cum_filled_qty": "0",
            },
        )
        view = _view(main_state=S4_HEDGE_PENDING)
        preview = _preview()
    else:
        from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_FILLED, REHEDGE_ACTIVE, TP_FILLED

        doc = _session(
            accounting={"long_qty": "500", "short_qty": "125"},
            hedge_close_25_fill_confirmed=True,
            hedge_lifecycle_p1hfg={
                "schema": "p1hfg_v1",
                "hedge_state": HEDGE_FILLED,
                "close_rest_state": "CLOSE_REST_ACTIVE",
                "close_rest_order_id": "cr-oid",
                "rehedge_state": REHEDGE_ACTIVE,
                "tp_state": TP_FILLED,
                "first_tp_done": True,
            },
        )
        from hlm.core.state_machine.constants import S8_HEDGE_CYCLE_ACTIVE

        view = _view(main_state=S8_HEDGE_CYCLE_ACTIVE)
        preview = _preview()

    pipe.run_tick(
        state_view=view,
        session=TradingSessionView.from_mapping(doc),
        profile=LONG_PRIMARY_PROFILE,
        preview=preview,
    )
    first_total = transport.create_calls + transport.amend_calls + transport.cancel_calls
    out2 = pipe.run_tick(
        state_view=view,
        session=TradingSessionView.from_mapping(doc),
        profile=LONG_PRIMARY_PROFILE,
        preview=preview,
    )
    second_total = transport.create_calls + transport.amend_calls + transport.cancel_calls
    assert second_total == first_total
    assert pipe.pending_ambiguous_operation_keys or any(
        a.skipped_reason == AUTH_AMBIGUOUS_BLOCKS_RESUBMIT for a in out2.attempts
    )


def test_lost_ack_reconciliation_authorizes_without_resubmit() -> None:
    transport = CountingTransport(phase=ExecutionOutcomePhase.ACK_AMBIGUOUS)
    pipe = _pipe(transport)
    doc = _session()
    view = _view(main_state=S3_LONG_CONFIRMED)
    out1 = pipe.run_tick(
        state_view=view,
        session=TradingSessionView.from_mapping(doc),
        profile=LONG_PRIMARY_PROFILE,
        preview=_preview(),
    )
    assert transport.create_calls == 1
    key = next(i.operation_key for i in out1.attempts if i.action == "HEDGE_OPEN_50")
    assert key in pipe.pending_ambiguous_operation_keys
    pipe.authorize_operations_after_reconciliation(frozenset({key}))
    assert key not in pipe.pending_ambiguous_operation_keys
    assert key in pipe.prior_executed_operation_keys
    calls_after_recon = transport.create_calls
    pipe.run_tick(
        state_view=view,
        session=TradingSessionView.from_mapping(doc),
        profile=LONG_PRIMARY_PROFILE,
        preview=_preview(),
    )
    assert transport.create_calls == calls_after_recon


def test_three_hedge_cycles_same_trade_generation_long_and_short() -> None:
    from research_charts.hlm_hedge_lifecycle_v1 import CLOSE_REST_FILLED, HEDGE_FILLED, TP_FILLED
    from hlm.core.state_machine.constants import S8_HEDGE_CYCLE_ACTIVE

    for profile, side in ((LONG_PRIMARY_PROFILE, "long"), (profile_for_side("short"), "short")):
        transport = CountingTransport()
        pipe = _pipe(transport)
        keys: list[str] = []
        for hc in (0, 1, 2):
            long_q, short_q = ("500", "125") if side == "long" else ("125", "500")
            pa = {
                "source": "rest_position_snapshot",
                "data_validity": "valid",
                "freshness": "fresh",
                "long_state": "CONFIRMED_ACTIVE",
                "short_state": "CONFIRMED_ACTIVE",
                "observed_rest_long_qty": long_q,
                "observed_rest_short_qty": short_q,
                "snapshot_timestamp": time.time(),
            }
            doc = _session(
                primary_side=side,
                trade_generation=1,
                accounting={"long_qty": long_q, "short_qty": short_q},
                position_authority=pa,
                hedge_close_25_fill_confirmed=True,
                hedge_lifecycle_p1hfg={
                    "schema": "p1hfg_v1",
                    "rehedge_cycle_gen": hc,
                    "hedge_state": HEDGE_FILLED,
                    "hedge_cum_filled_qty": "250",
                    "tp_state": TP_FILLED,
                    "first_tp_done": True,
                    "close_rest_state": CLOSE_REST_FILLED,
                    "close_rest_done": True,
                    "rehedge_state": "REHEDGE_PREPARED",
                },
            )
            view = _view(primary_side=side, main_state=S8_HEDGE_CYCLE_ACTIVE, trade_generation=1)
            out = pipe.run_tick(
                state_view=view,
                session=TradingSessionView.from_mapping(doc),
                profile=profile,
                preview=_preview(primary_side=side),
            )
            for a in out.attempts:
                if a.action == "RE_HEDGE_50" and a.transport_kind == "create":
                    keys.append(a.operation_key)
        assert len(keys) == 3
        assert len(set(keys)) == 3


def test_dynamic_be_two_trading_stops() -> None:
    from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_FILLED, TP_FILLED

    doc = _session(
        hlm_main_state=S7_PARTIAL_TP_COMPLETE,
        accounting={"long_qty": "500", "short_qty": "250"},
        exit_levels={"long_tp_price": "0.1100", "short_sl_price": "0.0950"},
        dynamic_be_exit_armed=True,
        dynamic_be_exit_enabled=True,
        hedge_lifecycle_p1hfg={
            "schema": "p1hfg_v1",
            "hedge_state": HEDGE_FILLED,
            "hedge_cum_filled_qty": "250",
            "tp_state": TP_FILLED,
            "first_tp_done": True,
        },
    )
    view = _view(main_state=S7_PARTIAL_TP_COMPLETE)
    transport = CountingTransport()
    out = _pipe(transport).run_tick(
        state_view=view,
        session=TradingSessionView.from_mapping(doc),
        profile=LONG_PRIMARY_PROFILE,
        preview=_preview(),
    )
    assert any(a.action == "DYNAMIC_BE_EXIT_SYNC" for a in out.attempts)
    assert transport.trading_stop_calls == 2
    be_attempt = next(a for a in out.attempts if a.action == "DYNAMIC_BE_EXIT_SYNC")
    assert be_attempt.transport_kind == "trading_stop"


def test_order_trigger_amend_one_amend() -> None:
    doc = _session(
        order_map={"hedge-50": {"order_id": "hedge-oid-stable"}},
        hedge_lifecycle_p1hfg={"schema": "p1hfg_v1", "hedge_state": "HEDGE_PENDING_TRIGGER"},
    )
    view = _view(main_state=S4_HEDGE_PENDING)
    transport = CountingTransport()
    _pipe(transport).run_tick(
        state_view=view,
        session=TradingSessionView.from_mapping(doc),
        profile=LONG_PRIMARY_PROFILE,
        preview=_preview(),
    )
    assert transport.amend_calls >= 1
    assert transport.create_calls == 0