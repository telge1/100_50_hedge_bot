"""Phase 3b.3 central reconciliation foundation — deterministic fake REST."""

from __future__ import annotations

from decimal import Decimal

import pytest

from hlm.core.direction.profile import LONG_PRIMARY_PROFILE, SHORT_PRIMARY_PROFILE
from hlm.exchange.bybit.rest.models import (
    ExchangeReadOutcome,
    ExecutionHistoryReadResult,
    ExecutionSnapshot,
    HistoricalOrderSnapshot,
    HistoryQueryScope,
    OpenOrderSnapshot,
    OpenOrdersQueryScope,
    OpenOrdersReadResult,
    OrderHistoryReadResult,
    PaginatedReadStats,
    PaginationTerminationReason,
)
from hlm.reconciliation import (
    CentralReconciliationEvaluator,
    CentralReconciliationRequest,
    ExecutionIdentityRegistry,
    OrderCorrelationKey,
    OrderLifecycleState,
    ReconciliationScope,
)
from hlm.reconciliation.order_state import classify_order_lifecycle

_SCOPE = ReconciliationScope(symbol="DOGEUSDT", live_setup_id="hlm-test-live", trade_generation=1)
_KEY_HEDGE = OrderCorrelationKey(order_id="ord-hedge", order_link_id="h:hedge", position_idx=2)
_KEY_PRIMARY = OrderCorrelationKey(order_id="ord-long", order_link_id="h:entry", position_idx=1)


def _open_row(**kw) -> OpenOrderSnapshot:
    base = dict(
        orderId="ord-hedge",
        orderLinkId="h:hedge",
        symbol="DOGEUSDT",
        side="Sell",
        positionIdx=2,
        orderStatus="New",
        orderType="Market",
        price="0",
        triggerPrice="",
        qty="250",
        cumExecQty="0",
        leavesQty="250",
        updatedTime="6000",
        createTime="5000",
        reduceOnly=False,
        stopOrderType="",
    )
    base.update(kw)
    snap = OpenOrderSnapshot.from_legacy_dict(base)
    assert snap is not None
    return snap


def _hist_row(**kw) -> HistoricalOrderSnapshot:
    raw = {
        "symbol": "DOGEUSDT",
        "orderId": "ord-hedge",
        "orderLinkId": "h:hedge",
        "side": "Sell",
        "positionIdx": 2,
        "orderStatus": "Filled",
        "orderType": "Market",
        "qty": "250",
        "cumExecQty": "250",
        "leavesQty": "0",
        "avgPrice": "0.1",
    }
    raw.update(kw)
    return HistoricalOrderSnapshot(
        symbol="DOGEUSDT",
        order_id=str(raw["orderId"]),
        order_link_id=str(raw["orderLinkId"]),
        side=str(raw["side"]),
        position_idx=int(raw["positionIdx"]),
        order_status=str(raw["orderStatus"]),
        order_type=str(raw["orderType"]),
        qty=str(raw["qty"]),
        cum_exec_qty=str(raw["cumExecQty"]),
        leaves_qty=str(raw["leavesQty"]),
        avg_price=raw.get("avgPrice"),
        created_time_ms=None,
        updated_time_ms=None,
        raw=raw,
    )


def test_missing_open_order_without_history_is_unresolved() -> None:
    state, reason, _ = classify_order_lifecycle(open_order=None, history_order=None, open_book_complete=True)
    assert state == OrderLifecycleState.UNRESOLVED
    assert reason == "no_order_proof"


def test_open_partial_fill_state() -> None:
    row = _open_row(orderStatus="PartiallyFilled", cumExecQty="125", leavesQty="125")
    state, _, _ = classify_order_lifecycle(open_order=row, history_order=None)
    assert state == OrderLifecycleState.PARTIALLY_FILLED


def test_history_confirmed_filled() -> None:
    state, _, _ = classify_order_lifecycle(open_order=None, history_order=_hist_row())
    assert state == OrderLifecycleState.FILLED


def test_evaluator_hedge_fill_long_primary() -> None:
    ev = CentralReconciliationEvaluator()
    open_res = OpenOrdersReadResult(
        outcome=ExchangeReadOutcome.SUCCESS,
        symbol="DOGEUSDT",
        orders=(),
        snapshot_complete=True,
        pagination_complete=True,
        scope=OpenOrdersQueryScope(symbol="DOGEUSDT"),
    )
    hist_res = OrderHistoryReadResult(
        outcome=ExchangeReadOutcome.SUCCESS,
        symbol="DOGEUSDT",
        scope=HistoryQueryScope(symbol="DOGEUSDT", order_id="ord-hedge"),
        orders=(_hist_row(),),
        snapshot_complete=True,
        stats=PaginatedReadStats(pagination_complete=True, termination_reason=PaginationTerminationReason.COMPLETE),
    )
    out = ev.evaluate(
        CentralReconciliationRequest(
            scope=_SCOPE,
            profile=LONG_PRIMARY_PROFILE,
            order_keys=(_KEY_HEDGE,),
            open_orders=open_res,
            order_history=hist_res,
            position_bundle={"freshness": "fresh", "long_state": "CONFIRMED_ACTIVE", "short_state": "CONFIRMED_ACTIVE"},
        )
    )
    assert len(out.orders) == 1
    assert out.orders[0].lifecycle == OrderLifecycleState.FILLED
    assert out.orders[0].leg_role is not None and out.orders[0].leg_role.role == "hedge"
    assert out.position is not None and out.position.confirmed


@pytest.mark.parametrize("profile,idx", [(LONG_PRIMARY_PROFILE, 1), (SHORT_PRIMARY_PROFILE, 2)])
def test_mirrored_primary_open_acknowledged(profile, idx: int) -> None:
    key = OrderCorrelationKey(order_id="o1", order_link_id="h:entry", position_idx=idx)
    out = CentralReconciliationEvaluator().evaluate(
        CentralReconciliationRequest(
            scope=_SCOPE,
            profile=profile,
            order_keys=(key,),
            acknowledged_orders=frozenset({"o1"}),
        )
    )
    assert out.orders[0].lifecycle == OrderLifecycleState.ACKNOWLEDGED
    assert out.orders[0].leg_role.role == "primary"


def test_partial_tp_hedge_reduce_open_partial() -> None:
    row = _open_row(orderStatus="PartiallyFilled", cumExecQty="62.5", leavesQty="187.5", qty="250")
    out = CentralReconciliationEvaluator().evaluate(
        CentralReconciliationRequest(
            scope=_SCOPE,
            profile=LONG_PRIMARY_PROFILE,
            order_keys=(_KEY_HEDGE,),
            open_orders=OpenOrdersReadResult(
                outcome=ExchangeReadOutcome.SUCCESS,
                symbol="DOGEUSDT",
                orders=(row,),
                snapshot_complete=True,
                pagination_complete=True,
            ),
        )
    )
    assert out.orders[0].lifecycle == OrderLifecycleState.PARTIALLY_FILLED


def test_rehedge_amend_unresolved_without_history() -> None:
    out = CentralReconciliationEvaluator().evaluate(
        CentralReconciliationRequest(
            scope=_SCOPE,
            profile=LONG_PRIMARY_PROFILE,
            order_keys=(OrderCorrelationKey(order_id="amend-1", position_idx=2),),
            open_orders=OpenOrdersReadResult(
                outcome=ExchangeReadOutcome.SUCCESS,
                symbol="DOGEUSDT",
                orders=(),
                snapshot_complete=True,
                pagination_complete=True,
            ),
        )
    )
    assert out.orders[0].lifecycle == OrderLifecycleState.UNRESOLVED
    assert out.orders[0].reason in ("missing_open_not_proof", "no_order_proof")


def test_duplicate_execution_identity() -> None:
    reg = ExecutionIdentityRegistry()
    ev = CentralReconciliationEvaluator(execution_registry=reg)
    snap = ExecutionSnapshot(
        symbol="DOGEUSDT",
        order_id="ord-hedge",
        order_link_id="h:hedge",
        execution_id="exec-1",
        side="Sell",
        position_idx=2,
        exec_price=Decimal("0.1"),
        exec_qty=Decimal("250"),
        exec_value=None,
        exec_fee=None,
        fee_currency=None,
        exec_time_ms="6000",
        exec_type="Trade",
        is_maker=False,
        order_status="Filled",
        cum_exec_qty=Decimal("250"),
        raw={"execId": "exec-1"},
    )
    hist = ExecutionHistoryReadResult(
        outcome=ExchangeReadOutcome.SUCCESS,
        symbol="DOGEUSDT",
        scope=HistoryQueryScope(symbol="DOGEUSDT"),
        executions=(snap, snap),
        snapshot_complete=True,
        duplicate_suppressed=1,
    )
    first = ev.evaluate(
        CentralReconciliationRequest(scope=_SCOPE, profile=LONG_PRIMARY_PROFILE, execution_history=hist)
    )
    assert len(first.executions) == 2
    assert first.executions[0].duplicate_of_prior is False
    assert first.executions[1].duplicate_of_prior is True


def test_incomplete_pagination_blocks_complete() -> None:
    out = CentralReconciliationEvaluator().evaluate(
        CentralReconciliationRequest(
            scope=_SCOPE,
            profile=LONG_PRIMARY_PROFILE,
            order_keys=(_KEY_HEDGE,),
            order_history=OrderHistoryReadResult(
                outcome=ExchangeReadOutcome.SUCCESS,
                symbol="DOGEUSDT",
                scope=HistoryQueryScope(symbol="DOGEUSDT"),
                orders=(),
                snapshot_complete=True,
                stats=PaginatedReadStats(pagination_complete=False),
            ),
        )
    )
    assert out.rest_complete is False
    assert "order_history_incomplete" in out.blockers


def test_conflicting_open_and_history_unresolved() -> None:
    open_row = _open_row(orderStatus="Filled", cumExecQty="250", leavesQty="0")
    hist = _hist_row(orderStatus="Cancelled", cumExecQty="0", leavesQty="0")
    out = CentralReconciliationEvaluator().evaluate(
        CentralReconciliationRequest(
            scope=_SCOPE,
            profile=LONG_PRIMARY_PROFILE,
            order_keys=(_KEY_HEDGE,),
            open_orders=OpenOrdersReadResult(
                outcome=ExchangeReadOutcome.SUCCESS,
                symbol="DOGEUSDT",
                orders=(open_row,),
                snapshot_complete=True,
                pagination_complete=True,
            ),
            order_history=OrderHistoryReadResult(
                outcome=ExchangeReadOutcome.SUCCESS,
                symbol="DOGEUSDT",
                scope=HistoryQueryScope(symbol="DOGEUSDT"),
                orders=(hist,),
                snapshot_complete=True,
                stats=PaginatedReadStats(pagination_complete=True),
            ),
        )
    )
    assert out.orders[0].lifecycle == OrderLifecycleState.UNRESOLVED
    assert "open_history_status_mismatch" in out.orders[0].conflicts


def test_position_qty_change_alone_does_not_confirm_fill() -> None:
    """Position bundle present but no order/execution proof → order stays unresolved."""
    out = CentralReconciliationEvaluator().evaluate(
        CentralReconciliationRequest(
            scope=_SCOPE,
            profile=LONG_PRIMARY_PROFILE,
            order_keys=(_KEY_PRIMARY,),
            position_bundle={
                "freshness": "fresh",
                "long_state": "CONFIRMED_ACTIVE",
                "current_long_qty": "500",
            },
        )
    )
    assert out.orders[0].lifecycle == OrderLifecycleState.UNRESOLVED
    assert out.position is not None