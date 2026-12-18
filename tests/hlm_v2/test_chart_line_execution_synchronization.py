"""Phase 4a.3 — chart line execution synchronization (harness)."""

from __future__ import annotations

import pytest

from hlm.chart import (
    ChartLineWriteCommand,
    ChartLineWriteKind,
    ChartPricePrecision,
    ChartSessionScope,
    ChartLineExecutionSynchronizer,
)
from hlm.chart.constants import (
    HEDGE_ACTION_HEDGE_CLOSE_25,
    HEDGE_ACTION_HEDGE_CLOSE_REST,
    HEDGE_ACTION_HEDGE_OPEN_50,
    HEDGE_ACTION_INITIAL_LONG_TP,
    HEDGE_ACTION_PRIMARY_ENTRY,
    HEDGE_ACTION_RE_HEDGE_50,
)
from hlm.chart.amend_routing import amend_action_for_hedge_line
from hlm.core.direction.profile import LONG_PRIMARY_PROFILE, SHORT_PRIMARY_PROFILE
from hlm.core.models.session import TradingSessionView
from hlm.core.state_machine.constants import S4_HEDGE_PENDING, S3_LONG_CONFIRMED
from hlm.execution import CentralExecutionPort, ExecutionOutcomePhase, ExecutionSessionBinding, TransportExchangeResponse
from hlm.execution.integrated_trading_pipeline import IntegratedTradingExecutionPipeline
from hlm.execution.submission_guard import InFlightOperationGuard
from hlm.safety import AUTH_AMBIGUOUS_BLOCKS_RESUBMIT, AuthorizationContext, CentralSafetyPolicy  # noqa: F401

from tests.hlm_v2.test_central_trading_manager_foundation import _view

_SYM = "DOGEUSDT"
_LIVE = "chart4a3-live"
_PREC = ChartPricePrecision(__import__("decimal").Decimal("0.00001"), 5)


class CountingTransport:
    def __init__(self, phase=ExecutionOutcomePhase.ACK_ACCEPTED):
        self.amend_calls = 0
        self.cancel_calls = 0
        self.trading_stop_calls = 0
        self._phase = phase
        self.last_amend_order_id: str | None = None

    def create_order(self, request):
        return TransportExchangeResponse(phase=self._phase, ret_code=0, dry_run=True, order_id="c")

    def amend_order(self, request):
        self.amend_calls += 1
        self.last_amend_order_id = request.order_id
        return TransportExchangeResponse(phase=self._phase, ret_code=0, dry_run=False, order_id=request.order_id)

    def cancel_order(self, request):
        self.cancel_calls += 1
        return TransportExchangeResponse(phase=self._phase, ret_code=0, dry_run=False, order_id=request.order_id or "x")

    def set_trading_stop(self, request):
        self.trading_stop_calls += 1
        return TransportExchangeResponse(phase=self._phase, ret_code=0, dry_run=True, endpoint="/v5/position/trading-stop")


def _scope(**over) -> ChartSessionScope:
    base = dict(symbol=_SYM, live_setup_id=_LIVE, trade_generation=1, primary_side="long")
    base.update(over)
    return ChartSessionScope(**base)


def _pipe(transport: CountingTransport, *, short_real: bool = False) -> IntegratedTradingExecutionPipeline:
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
        authorization_context=AuthorizationContext(
            coordinator_trading_authorized=True,
            exchange_writes_allowed=True,
            real_execution_armed=True,
            short_primary_real_permitted=short_real,
            authorized_trade_generation=1,
        ),
    )


def _preview_line(ref: str, action: str, *, raw: str, ex: str, limit: str | None = None) -> dict:
    row = {
        "live_line_ref": ref,
        "hedge_action": action,
        "trigger_price_raw": raw,
        "trigger_price_exchange": ex,
        "operator_requested_price": raw,
        "exchange_requested_price": ex,
    }
    if limit is not None:
        row["limit_price_exchange"] = limit
    return row


@pytest.mark.parametrize(
    "action,expected_amend",
    [
        (HEDGE_ACTION_PRIMARY_ENTRY, "ENTRY_LIMIT_AMEND"),
        (HEDGE_ACTION_HEDGE_OPEN_50, "ORDER_TRIGGER_AMEND"),
        (HEDGE_ACTION_HEDGE_CLOSE_25, "ORDER_TRIGGER_AMEND"),
        (HEDGE_ACTION_RE_HEDGE_50, "REHEDGE_QTY_AMEND"),
        (HEDGE_ACTION_HEDGE_CLOSE_REST, "CLOSE_REST_QTY_AMEND"),
        (HEDGE_ACTION_INITIAL_LONG_TP, "INITIAL_LONG_TP_TRADING_STOP"),
    ],
)
def test_hedge_line_amend_routing(action, expected_amend):
    assert amend_action_for_hedge_line(action) == expected_amend


@pytest.mark.parametrize("profile", [LONG_PRIMARY_PROFILE, SHORT_PRIMARY_PROFILE])
def test_operator_edit_dispatches_single_amend_with_stable_order_id(profile):
    transport = CountingTransport()
    sync = ChartLineExecutionSynchronizer(
        pipeline=_pipe(transport, short_real=profile.is_short_primary())
    )
    preview = {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "revision": 1,
        "primary_side": "long" if profile.is_long_primary() else "short",
        "action_lines": [_preview_line("ll-h", HEDGE_ACTION_HEDGE_OPEN_50, raw="0.10", ex="0.10000")],
    }
    session = {
        "order_map": {"ll-h": {"order_id": "hedge-oid-1", "order_link_id": "link-h", "hedge_action": HEDGE_ACTION_HEDGE_OPEN_50}},
        "hedge_lifecycle_p1hfg": {"hedge_order_id": "hedge-oid-1"},
    }
    view = _view(live_setup_id=_LIVE, primary_side=preview["primary_side"], main_state=S4_HEDGE_PENDING)
    write_cmd = ChartLineWriteCommand(
        kind=ChartLineWriteKind.UPDATE_OPERATOR_PRICE,
        scope=_scope(primary_side=preview["primary_side"]),
        expected_preview_revision=1,
        live_line_ref="ll-h",
        operator_trigger_raw="0.11",
        precision=_PREC,
    )
    _, attempt = sync.sync_operator_price_edit(
        write_cmd, preview=preview, session_doc=session, state_view=view, profile=profile
    )
    assert attempt is not None and attempt.transport_kind == "amend"
    assert transport.amend_calls == 1
    assert transport.last_amend_order_id == "hedge-oid-1"
    assert preview["action_lines"][0]["live_line_ref"] == "ll-h"


def test_three_tier_price_fields_on_edit():
    sync = ChartLineExecutionSynchronizer()
    preview = {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "revision": 1,
        "action_lines": [_preview_line("ll-p", HEDGE_ACTION_HEDGE_OPEN_50, raw="0.10", ex="0.10000")],
    }
    sync.writer.apply(
        ChartLineWriteCommand(
            kind=ChartLineWriteKind.UPDATE_OPERATOR_PRICE,
            scope=_scope(),
            expected_preview_revision=1,
            live_line_ref="ll-p",
            operator_trigger_raw="0.12",
            precision=_PREC,
        ),
        preview=preview,
        session_doc={},
    )
    row = preview["action_lines"][0]
    assert row["operator_requested_price"] == "0.12"
    assert row["exchange_requested_price"] == "0.12000"


def test_stale_rest_confirmation_does_not_overwrite_newer_operator_edit():
    sync = ChartLineExecutionSynchronizer()
    preview = {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "revision": 3,
        "action_lines": [
            {
                "live_line_ref": "ll-c",
                "hedge_action": HEDGE_ACTION_HEDGE_OPEN_50,
                "operator_edit_seq": 2,
                "trigger_price_exchange": "0.12000",
            }
        ],
    }
    session = {"order_map": {"ll-c": {"order_id": "o1", "pending_operator_edit_seq": 2}}}
    assert not sync.apply_rest_order_confirmation(
        live_line_ref="ll-c",
        confirmed_price="0.10000",
        operator_edit_seq=1,
        preview=preview,
        session_doc=session,
    )
    applied = sync.apply_rest_order_confirmation(
        live_line_ref="ll-c",
        confirmed_price="0.12000",
        operator_edit_seq=2,
        preview=preview,
        session_doc=session,
    )
    assert applied
    assert session["order_map"]["ll-c"]["confirmed_exchange_price"] == "0.12000"


def test_unbound_remove_local_only():
    sync = ChartLineExecutionSynchronizer(pipeline=_pipe(CountingTransport()))
    preview = {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "revision": 1,
        "action_lines": [_preview_line("ll-r", HEDGE_ACTION_HEDGE_OPEN_50, raw="0.1", ex="0.10000")],
    }
    out, attempt = sync.sync_remove_line(
        ChartLineWriteCommand(
            kind=ChartLineWriteKind.REMOVE_LINE,
            scope=_scope(),
            expected_preview_revision=1,
            live_line_ref="ll-r",
        ),
        preview=preview,
        session_doc={},
        state_view=_view(live_setup_id=_LIVE),
        profile=LONG_PRIMARY_PROFILE,
    )
    assert out.ok and preview["action_lines"] == []
    assert attempt is None


def test_bound_remove_requires_cancel_and_retains_line_until_terminal():
    transport = CountingTransport()
    sync = ChartLineExecutionSynchronizer(pipeline=_pipe(transport))
    preview = {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "revision": 1,
        "action_lines": [_preview_line("ll-b", HEDGE_ACTION_HEDGE_CLOSE_REST, raw="0.1", ex="0.10000")],
    }
    session = {"order_map": {"ll-b": {"order_id": "cr-1", "order_link_id": "lk"}}}
    out, attempt = sync.sync_remove_line(
        ChartLineWriteCommand(
            kind=ChartLineWriteKind.REMOVE_LINE,
            scope=_scope(),
            expected_preview_revision=1,
            live_line_ref="ll-b",
        ),
        preview=preview,
        session_doc=session,
        state_view=_view(live_setup_id=_LIVE, main_state=S3_LONG_CONFIRMED),
        profile=LONG_PRIMARY_PROFILE,
    )
    assert out.requires_exchange_cancel
    assert len(preview["action_lines"]) == 1
    assert transport.cancel_calls == 1
    assert session["order_map"]["ll-b"]["order_id"] == "cr-1"
    sync.finalize_cancel_terminal(live_line_ref="ll-b", preview=preview, session_doc=session)
    assert preview["action_lines"] == []
    assert "ll-b" not in session["order_map"]


def test_ambiguous_amend_blocks_duplicate_transport():
    transport = CountingTransport(phase=ExecutionOutcomePhase.ACK_AMBIGUOUS)
    pipe = _pipe(transport)
    sync = ChartLineExecutionSynchronizer(pipeline=pipe)
    preview = {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "revision": 1,
        "action_lines": [_preview_line("ll-a", HEDGE_ACTION_HEDGE_OPEN_50, raw="0.10", ex="0.10000")],
    }
    session = {
        "order_map": {"ll-a": {"order_id": "h1", "order_link_id": "l1"}},
        "hedge_lifecycle_p1hfg": {"hedge_order_id": "h1"},
    }
    cmd = ChartLineWriteCommand(
        kind=ChartLineWriteKind.UPDATE_OPERATOR_PRICE,
        scope=_scope(),
        expected_preview_revision=1,
        live_line_ref="ll-a",
        operator_trigger_raw="0.11",
        precision=_PREC,
    )
    view = _view(live_setup_id=_LIVE, main_state=S4_HEDGE_PENDING)
    _, a1 = sync.sync_operator_price_edit(cmd, preview=preview, session_doc=session, state_view=view, profile=LONG_PRIMARY_PROFILE)
    assert transport.amend_calls == 1
    assert a1 and a1.result and a1.result.phase == ExecutionOutcomePhase.ACK_AMBIGUOUS
    cmd2 = ChartLineWriteCommand(
        kind=ChartLineWriteKind.UPDATE_OPERATOR_PRICE,
        scope=_scope(),
        expected_preview_revision=2,
        live_line_ref="ll-a",
        operator_trigger_raw="0.12",
        precision=_PREC,
    )
    _, a2 = sync.sync_operator_price_edit(cmd2, preview=preview, session_doc=session, state_view=view, profile=LONG_PRIMARY_PROFILE)
    assert a2 and a2.skipped_reason == "ambiguous_outcome_requires_rest_reconciliation"
    assert transport.amend_calls == 1