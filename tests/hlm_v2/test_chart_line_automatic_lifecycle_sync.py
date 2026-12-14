"""Phase 4a.4 — automatic chart lifecycle synchronization."""

from __future__ import annotations

import pytest

from hlm.chart import (
    AutomaticChartLifecycleSynchronizer,
    ChartLineWriteCommand,
    ChartLineWriteKind,
    ChartPricePrecision,
    ChartSessionScope,
    ConfirmedFillEvent,
    ConfirmedFillKind,
    CentralChartLineManagerReset,
)
from hlm.chart.reset import ChartResetGateSnapshot, ChartResetRequest
from hlm.chart.constants import HEDGE_ACTION_HEDGE_CLOSE_REST, HEDGE_ACTION_HEDGE_OPEN_50, HEDGE_ACTION_RE_HEDGE_50
from hlm.core.direction.profile import LONG_PRIMARY_PROFILE, SHORT_PRIMARY_PROFILE
from hlm.core.state_machine.constants import S8_HEDGE_CYCLE_ACTIVE
from hlm.execution import CentralExecutionPort, ExecutionOutcomePhase, ExecutionSessionBinding, TransportExchangeResponse
from hlm.execution.integrated_trading_pipeline import IntegratedTradingExecutionPipeline
from hlm.execution.submission_guard import InFlightOperationGuard
from hlm.safety import AuthorizationContext, CentralSafetyPolicy

from tests.hlm_v2.test_central_trading_manager_foundation import _preview, _view

_SYM = "DOGEUSDT"
_LIVE = "chart4a4-live"
_OLD_LIVE = "hlm-dogeusdt-old-live"
_PREC = ChartPricePrecision(__import__("decimal").Decimal("0.00001"), 5)


class AmendRecordingTransport:
    def __init__(self) -> None:
        self.amend_calls = 0
        self.create_calls = 0
        self.last_amend_qty: str | None = None
        self.last_amend_trigger: str | None = None
        self.last_order_id: str | None = None

    def create_order(self, request):
        self.create_calls += 1
        return TransportExchangeResponse(phase=ExecutionOutcomePhase.ACK_ACCEPTED, ret_code=0, dry_run=True, order_id="c")

    def amend_order(self, request):
        self.amend_calls += 1
        self.last_order_id = request.order_id
        self.last_amend_qty = getattr(request, "qty", None)
        self.last_amend_trigger = getattr(request, "trigger_price", None)
        return TransportExchangeResponse(
            phase=ExecutionOutcomePhase.ACK_ACCEPTED,
            ret_code=0,
            dry_run=False,
            order_id=request.order_id,
        )

    def cancel_order(self, request):
        return self.create_order(request)

    def set_trading_stop(self, request):
        return self.create_order(request)


def _scope(**over) -> ChartSessionScope:
    base = dict(symbol=_SYM, live_setup_id=_LIVE, trade_generation=1, primary_side="long")
    base.update(over)
    return ChartSessionScope(**base)


def _sync(transport: AmendRecordingTransport, *, short_real: bool = False) -> AutomaticChartLifecycleSynchronizer:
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
        authorization_context=AuthorizationContext(
            coordinator_trading_authorized=True,
            exchange_writes_allowed=True,
            real_execution_armed=True,
            short_primary_real_permitted=short_real,
            authorized_trade_generation=1,
        ),
    )
    sync = AutomaticChartLifecycleSynchronizer()
    sync.harness.trading_pipeline = pipe
    sync.execution_sync.pipeline = pipe
    return sync


@pytest.mark.parametrize("profile", [LONG_PRIMARY_PROFILE, SHORT_PRIMARY_PROFILE])
def test_hedge_fill_projects_close_rest_with_signed_offset(profile):
    transport = AmendRecordingTransport()
    sync = _sync(transport, short_real=profile.is_short_primary())
    side = "long" if profile.is_long_primary() else "short"
    preview = {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "revision": 5,
        "primary_side": side,
        "action_lines": [],
    }
    session: dict = {"symbol": _SYM, "hedge_lifecycle_p1hfg": {}}
    event = ConfirmedFillEvent(
        kind=ConfirmedFillKind.HEDGE_OPEN_FILL,
        correlation_id="fill-h1",
        trade_generation=1,
        live_setup_id=_LIVE,
        fill_seq=1,
        executed_price="0.04950",
        signed_close_rest_offset_pct="+0.3",
        order_id="hedge-1",
        live_line_ref="ll-hedge",
        order_link_id="link-hedge",
        executed_qty="250",
    )
    out = sync.on_confirmed_fill(
        event,
        scope=_scope(primary_side=side),
        preview=preview,
        session_doc=session,
        state_view=_view(live_setup_id=_LIVE, primary_side=side),
        profile=profile,
        precision=_PREC,
    )
    assert out.applied
    cr = next(ln for ln in preview["action_lines"] if ln["hedge_action"] == HEDGE_ACTION_HEDGE_CLOSE_REST)
    assert cr["trigger_price_exchange"] == "0.04965"
    assert transport.create_calls == 0


def test_close_rest_fill_rehedge_qty_amend_125_to_250_single_amend():
    transport = AmendRecordingTransport()
    sync = _sync(transport)
    preview = {
        **_preview(),
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "revision": 10,
    }
    rh_line = next(ln for ln in preview["action_lines"] if ln["hedge_action"] == HEDGE_ACTION_RE_HEDGE_50)
    rh_ref = rh_line["live_line_ref"]
    trigger_before = rh_line["trigger_price_exchange"]
    session = {
        "symbol": _SYM,
        "accounting": {"long_qty": "500", "short_qty": "0"},
        "order_map": {rh_ref: {"order_id": "rh-oid", "order_link_id": "rh-link", "hedge_action": HEDGE_ACTION_RE_HEDGE_50}},
        "hedge_lifecycle_p1hfg": {"rehedge_order_id": "rh-oid", "rehedge_state": "REHEDGE_ACTIVE"},
    }
    sync.exchange_book.upsert("rh-oid", qty="125", trigger_price=trigger_before, order_link_id="rh-link", live_line_ref=rh_ref)
    event = ConfirmedFillEvent(
        kind=ConfirmedFillKind.CLOSE_REST_FILL,
        correlation_id="fill-cr",
        trade_generation=1,
        live_setup_id=_LIVE,
        fill_seq=3,
        order_id="cr-oid",
    )
    out = sync.on_confirmed_fill(
        event,
        scope=_scope(),
        preview=preview,
        session_doc=session,
        state_view=_view(live_setup_id=_LIVE, main_state=S8_HEDGE_CYCLE_ACTIVE),
        profile=LONG_PRIMARY_PROFILE,
        precision=_PREC,
    )
    assert out.applied
    assert transport.amend_calls == 1
    assert transport.create_calls == 0
    assert transport.last_amend_qty == "250"
    assert transport.last_order_id == "rh-oid"
    assert rh_line["trigger_price_exchange"] == trigger_before
    assert sync.exchange_book.get("rh-oid")["qty"] == "250"
    assert sync.exchange_book.get("rh-oid")["order_link_id"] == "rh-link"


def test_operator_newer_than_fill_blocks_close_rest_reprojection():
    transport = AmendRecordingTransport()
    sync = _sync(transport)
    preview = {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "revision": 2,
        "primary_side": "long",
        "action_lines": [
            {
                "hedge_action": HEDGE_ACTION_HEDGE_CLOSE_REST,
                "live_line_ref": "ll-cr",
                "operator_edit_seq": 5,
                "trigger_price_exchange": "0.05000",
            }
        ],
    }
    session = {"hedge_lifecycle_p1hfg": {}}
    event = ConfirmedFillEvent(
        kind=ConfirmedFillKind.HEDGE_OPEN_FILL,
        correlation_id="f",
        trade_generation=1,
        live_setup_id=_LIVE,
        fill_seq=2,
        executed_price="0.04950",
        signed_close_rest_offset_pct="+0.3",
    )
    out = sync.on_confirmed_fill(
        event,
        scope=_scope(),
        preview=preview,
        session_doc=session,
        state_view=_view(live_setup_id=_LIVE),
        profile=LONG_PRIMARY_PROFILE,
        precision=_PREC,
    )
    assert out.applied
    assert preview["action_lines"][0]["trigger_price_exchange"] == "0.05000"


def test_reset_then_stale_fill_cannot_rehydrate_old_setup_lines():
    sync = AutomaticChartLifecycleSynchronizer()
    reset = CentralChartLineManagerReset()
    scope_new = _scope(live_setup_id=_LIVE)
    assess = reset.assess(
        ChartResetRequest(scope=scope_new, mode="live_safe_setup", confirm=True, gate=ChartResetGateSnapshot(ok=True)),
        preview={"symbol": _SYM, "action_lines": []},
        session_doc={"order_map": {"old": {"order_id": "x"}}},
    )
    assert assess.ok
    stale_event = ConfirmedFillEvent(
        kind=ConfirmedFillKind.HEDGE_OPEN_FILL,
        correlation_id="old",
        trade_generation=1,
        live_setup_id=_OLD_LIVE,
        fill_seq=99,
    )
    blocker = sync.apply_stale_fill_after_reset(
        stale_event,
        scope=scope_new,
        preview={"revision": 40, "live_setup_id": _OLD_LIVE, "action_lines": [{"live_line_ref": "ghost"}]},
        reset_watermark=0,
    )
    assert blocker is not None
    seed = reset.build_fresh_preview_seed(
        scope=scope_new,
        preserved_preferences={"planned_long_qty": "500"},
        new_preview_id="hlm-prev-newsetup",
    )
    assert seed["action_lines"] == []
    assert seed["live_setup_id"] == _LIVE


@pytest.mark.parametrize("primary_side", ["long", "short"])
def test_reset_blocks_active_real_session(primary_side: str):
    out = CentralChartLineManagerReset().assess(
        ChartResetRequest(
            scope=_scope(primary_side=primary_side),
            mode="live_safe_setup",
            confirm=True,
            gate=ChartResetGateSnapshot(ok=True),
        ),
        preview={"action_lines": []},
        session_doc={"real_session_active": True, "accounting": {"long_qty": "1"}},
    )
    assert not out.ok
    assert "session:real_session_active" in out.blockers