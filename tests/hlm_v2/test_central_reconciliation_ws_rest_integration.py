"""Phase 3b.4 — isolated harness + CentralReconciliationEvaluator + targeted REST history."""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest

from hlm.exchange.bybit.rest import FakeBybitRestTransport, TransportEnvelope, history_scope_key
from hlm.exchange.bybit.rest.models import HistoryQueryScope
from hlm.positions import CentralPositionAuthority
from hlm.reconciliation import (
    CentralReconciliationEvaluator,
    ExecutionIdentityRegistry,
    IsolatedPrivateWsRestWorkerHarness,
    OrderCorrelationKey,
    OrderLifecycleState,
    OperationAmbiguityEvidence,
    ReconciliationIntegrationPlan,
    ReconciliationScope,
    WsRestConfirmationStatus,
    integrate_central_reconciliation_after_evidence,
    reconciliation_scope_from_harness,
)
from hlm.core.direction.profile import profile_for_side
from hlm.exchange.bybit.websocket.private import notification_from_normalized, normalize_private_ws_message

from tests.hlm_v2.test_reconciliation_isolated_private_ws_worker_integration import (
    _base_fake,
    _noop_sleep,
    _open_orders_with_filled,
    _order_fill_ws_line,
    _SeqTransport,
)
from tests.hlm_v2.test_position_authority_ws_rest_integration import _fake_positions

_FIX = Path(__file__).resolve().parent / "fixtures" / "exchange"
_SYM = "DOGEUSDT"
_ORDER_ID = "rest-order-1"
_LINK_HEDGE = "h:hedge"
_LINK_PRIMARY = "h:entry"


def _open_orders_for_idx(idx: int, *, link: str | None = None, updated_ms: int = 6_000) -> TransportEnvelope:
    link = link or (_LINK_HEDGE if idx == 2 else _LINK_PRIMARY)
    side = "Sell" if idx == 2 else "Buy"
    body = {
        "pages": [
            {
                "order_filter": "Order",
                "pagination_complete": True,
                "rows": [
                    {
                        "info": {
                            "symbol": _SYM,
                            "orderId": _ORDER_ID,
                            "orderLinkId": link,
                            "positionIdx": idx,
                            "side": side,
                            "orderStatus": "Filled",
                            "orderType": "Market",
                            "qty": "250",
                            "cumExecQty": "250",
                            "leavesQty": "0",
                            "updatedTime": str(1798560000000 + updated_ms),
                            "createTime": "1798560005000",
                            "price": "0.1",
                            "triggerPrice": "",
                            "reduceOnly": False,
                            "stopOrderType": "",
                        }
                    }
                ],
            },
            {"order_filter": "StopOrder", "pagination_complete": True, "rows": []},
        ]
    }
    return TransportEnvelope(ok=True, payload=body, extra={"exchange_time_ms": 1798560000000 + updated_ms})


def _open_orders_empty() -> TransportEnvelope:
    body = {
        "pages": [
            {"order_filter": "Order", "pagination_complete": True, "rows": []},
            {"order_filter": "StopOrder", "pagination_complete": True, "rows": []},
        ]
    }
    return TransportEnvelope(ok=True, payload=body, extra={"exchange_time_ms": 1798560007000})


def _hist_envelope(*, order_id: str = _ORDER_ID, link: str = _LINK_HEDGE, status: str = "Filled", cum: str = "250") -> TransportEnvelope:
    row = {
        "symbol": _SYM,
        "orderId": order_id,
        "orderLinkId": link,
        "positionIdx": 2,
        "side": "Sell",
        "orderStatus": status,
        "orderType": "Market",
        "qty": cum,
        "cumExecQty": cum,
        "leavesQty": "0" if status.lower() == "filled" else cum,
        "avgPrice": "0.1",
        "updatedTime": "1798560006000",
        "createTime": "1798560005000",
    }
    return TransportEnvelope(
        ok=True,
        payload={"ok": True, "list": [row], "pagination_complete": True},
    )


def _key(*, idx: int, link: str | None = None) -> OrderCorrelationKey:
    link = link or (_LINK_HEDGE if idx == 2 else _LINK_PRIMARY)
    return OrderCorrelationKey(order_id=_ORDER_ID, order_link_id=link, position_idx=idx)


def _plan_for_scenario(key: OrderCorrelationKey, *, execution: bool = False) -> ReconciliationIntegrationPlan:
    exec_keys = frozenset({key}) if execution else frozenset()
    return ReconciliationIntegrationPlan(order_keys=(key,), execution_history_keys=exec_keys)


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


async def _deliver_confirmed(
    authority: CentralPositionAuthority,
    evaluator: CentralReconciliationEvaluator,
    *,
    primary_side: str,
    position_idx: int,
    long_size: str,
    short_size: str = "0",
    open_orders_seq: list[TransportEnvelope] | None = None,
    inner_fake: FakeBybitRestTransport | None = None,
    plan: ReconciliationIntegrationPlan | None = None,
    trade_generation: int | str = 1,
) -> IsolatedPrivateWsRestWorkerHarness:
    inner = inner_fake or _fake_positions(long_size, short_size)
    oo = open_orders_seq if open_orders_seq is not None else [_open_orders_for_idx(position_idx)]
    transport = _SeqTransport(inner, open_orders_seq=oo)
    key = _key(idx=position_idx)
    integration_plan = plan or _plan_for_scenario(key)

    harness = IsolatedPrivateWsRestWorkerHarness(
        transport=transport,  # type: ignore[arg-type]
        symbols=(_SYM,),
        primary_side=primary_side,
        enabled=True,
        async_sleep=_noop_sleep,
        position_authority=authority,
        reconciliation_evaluator=evaluator,
        reconciliation_plan=lambda _ev: integration_plan,
        direction_profile=profile_for_side(primary_side),
        trade_generation=trade_generation,
    )
    norm = normalize_private_ws_message(
        json.loads(_order_fill_ws_line(idx=position_idx)),
        connection_instance_id=harness.connection_instance_id,
        connection_generation=1,
        active_connection_generation=1,
        received_at_mono=1.0,
        received_at_utc_iso="t",
    )
    await harness._confirmation_stack(1).deliver(notification_from_normalized(norm))
    return harness


@pytest.mark.parametrize("primary_side,idx", [("long", 1), ("short", 2)])
def test_mirrored_primary_open_in_open_book(
    authority: CentralPositionAuthority, evaluator: CentralReconciliationEvaluator, primary_side: str, idx: int
) -> None:
    async def _run() -> None:
        key = _key(idx=idx)
        harness = await _deliver_confirmed(
            authority,
            evaluator,
            primary_side=primary_side,
            position_idx=idx,
            long_size="500" if primary_side == "long" else "200",
            short_size="250" if primary_side == "long" else "400",
            plan=ReconciliationIntegrationPlan(order_keys=(key,)),
        )
        out = harness.receipt.reconciliation_outcomes[-1]
        assert not out.skipped
        assert harness.receipt.supplemental_order_history_reads == 0
        assert harness.receipt.supplemental_execution_history_reads == 0
        assert harness.receipt.evidence[-1].status == WsRestConfirmationStatus.CONFIRMED
        order_ev = out.evidence.orders[0]
        assert order_ev.lifecycle == OrderLifecycleState.FILLED
        assert order_ev.key.order_id == _ORDER_ID

    asyncio.run(_run())


def test_terminal_order_triggers_targeted_order_history_only(
    authority: CentralPositionAuthority, evaluator: CentralReconciliationEvaluator
) -> None:
    async def _run() -> None:
        key = _key(idx=2)
        scope = HistoryQueryScope(symbol=_SYM, order_id=_ORDER_ID)
        inner = _fake_positions("500", "250")
        inner.order_history = {history_scope_key(scope): _hist_envelope()}
        harness = await _deliver_confirmed(
            authority,
            evaluator,
            primary_side="long",
            position_idx=2,
            long_size="500",
            short_size="250",
            open_orders_seq=[_open_orders_empty()],
            inner_fake=inner,
            plan=ReconciliationIntegrationPlan(order_keys=(key,)),
        )
        assert harness.receipt.supplemental_order_history_reads == 1
        assert harness.receipt.supplemental_execution_history_reads == 0
        order_ev = harness.receipt.reconciliation_outcomes[-1].evidence.orders[0]
        assert order_ev.lifecycle == OrderLifecycleState.FILLED
        assert order_ev.confirmed

    asyncio.run(_run())


def test_multi_execution_preserves_per_fill_fields(
    authority: CentralPositionAuthority, evaluator: CentralReconciliationEvaluator
) -> None:
    async def _run() -> None:
        key = _key(idx=2)
        scope = HistoryQueryScope(symbol=_SYM, order_id=_ORDER_ID)
        rows = [
            {
                "execId": "e100",
                "orderId": _ORDER_ID,
                "orderLinkId": _LINK_HEDGE,
                "symbol": _SYM,
                "positionIdx": 2,
                "execPrice": "0.10",
                "execQty": "100",
                "execFee": "0.01",
                "feeCurrency": "USDT",
                "execTime": "1798560005001",
            },
            {
                "execId": "e101",
                "orderId": _ORDER_ID,
                "orderLinkId": _LINK_HEDGE,
                "symbol": _SYM,
                "positionIdx": 2,
                "execPrice": "0.11",
                "execQty": "100",
                "execFee": "0.02",
                "feeCurrency": "USDT",
                "execTime": "1798560005002",
            },
            {
                "execId": "e102",
                "orderId": _ORDER_ID,
                "orderLinkId": _LINK_HEDGE,
                "symbol": _SYM,
                "positionIdx": 2,
                "execPrice": "0.12",
                "execQty": "50",
                "execFee": "0.005",
                "feeCurrency": "USDT",
                "execTime": "1798560005003",
            },
        ]
        inner = _fake_positions("500", "250")
        inner.execution_list = {
            history_scope_key(scope): TransportEnvelope(
                ok=True,
                payload={"ok": True, "list": rows, "pagination_complete": True},
            )
        }
        harness = await _deliver_confirmed(
            authority,
            evaluator,
            primary_side="long",
            position_idx=2,
            long_size="500",
            short_size="250",
            inner_fake=inner,
            plan=_plan_for_scenario(key, execution=True),
        )
        assert harness.receipt.supplemental_execution_history_reads == 1
        execs = harness.receipt.reconciliation_outcomes[-1].evidence.executions
        assert len(execs) == 3
        qty_sum = sum(Decimal(e.exec_qty or "0") for e in execs)
        assert qty_sum == Decimal("250")
        fees = {e.exec_fee for e in execs}
        assert fees == {"0.01", "0.02", "0.005"}
        assert all(e.fee_currency == "USDT" for e in execs)
        assert len({e.exec_time_ms for e in execs}) == 3

    asyncio.run(_run())


def test_duplicate_exec_id_marked_on_replay_not_dropped(
    authority: CentralPositionAuthority, evaluator: CentralReconciliationEvaluator
) -> None:
    async def _run() -> None:
        key = _key(idx=2)
        scope = HistoryQueryScope(symbol=_SYM, order_id=_ORDER_ID)
        row = {
            "execId": "dup-e1",
            "orderId": _ORDER_ID,
            "symbol": _SYM,
            "positionIdx": 2,
            "execPrice": "0.1",
            "execQty": "100",
        }
        inner = _fake_positions("500", "250")
        inner.execution_list = {
            history_scope_key(scope): TransportEnvelope(
                ok=True,
                payload={"ok": True, "list": [row], "pagination_complete": True},
            )
        }
        plan = _plan_for_scenario(key, execution=True)
        harness1 = await _deliver_confirmed(
            authority, evaluator, primary_side="long", position_idx=2, long_size="500", short_size="250", inner_fake=inner, plan=plan
        )
        ex1 = harness1.receipt.reconciliation_outcomes[-1].evidence.executions[0]
        assert ex1.duplicate_of_prior is False

        harness2 = await _deliver_confirmed(
            authority, evaluator, primary_side="long", position_idx=2, long_size="500", short_size="250", inner_fake=inner, plan=plan
        )
        ex2 = harness2.receipt.reconciliation_outcomes[-1].evidence.executions[0]
        assert ex2.duplicate_of_prior is True
        assert ex2.reason == "duplicate_execution_id"
        assert ex2.exec_qty == "100"

    asyncio.run(_run())


def test_incomplete_execution_pagination_blocks_rest_complete(
    authority: CentralPositionAuthority, evaluator: CentralReconciliationEvaluator
) -> None:
    async def _run() -> None:
        key = _key(idx=2)
        scope = HistoryQueryScope(symbol=_SYM, order_id=_ORDER_ID)
        base = history_scope_key(replace(scope, cursor=None))
        row1 = {"execId": "p1", "orderId": _ORDER_ID, "symbol": _SYM, "execPrice": "1", "execQty": "100"}
        inner = _fake_positions("500", "250")
        inner.execution_list = {
            base: TransportEnvelope(
                ok=True,
                payload={"ok": True, "list": [row1], "nextPageCursor": "p2", "pagination_complete": True},
            ),
        }
        harness = await _deliver_confirmed(
            authority,
            evaluator,
            primary_side="long",
            position_idx=2,
            long_size="500",
            short_size="250",
            inner_fake=inner,
            plan=ReconciliationIntegrationPlan(
                order_keys=(key,),
                execution_history_keys=frozenset({key}),
                max_execution_history_pages=2,
            ),
        )
        out = harness.receipt.reconciliation_outcomes[-1]
        assert "execution_history_incomplete" in out.evidence.blockers or not out.evidence.rest_complete

    asyncio.run(_run())


def test_operation_ambiguity_blocks_resubmit(authority: CentralPositionAuthority, evaluator: CentralReconciliationEvaluator) -> None:
    async def _run() -> None:
        key = _key(idx=2)
        scope = reconciliation_scope_from_harness(
            symbol=_SYM, live_setup_id="isolated-hlm-live", trade_generation=1, account_scope="default"
        )
        ambiguity = OperationAmbiguityEvidence(
            scope=scope,
            operation_kind="amend",
            key=key,
            unresolved=True,
            reason="exchange_ack_stale",
        )
        harness = await _deliver_confirmed(
            authority,
            evaluator,
            primary_side="long",
            position_idx=2,
            long_size="500",
            short_size="250",
            plan=ReconciliationIntegrationPlan(order_keys=(key,), operation_ambiguities=(ambiguity,)),
        )
        ev = harness.receipt.reconciliation_outcomes[-1].evidence
        assert "operation_ambiguous_no_resubmit" in ev.blockers
        assert ev.operation_ambiguities[0].operation_kind == "amend"

    asyncio.run(_run())


def test_lifecycle_chain_hedge_partial_rehedge_close_rest(
    authority: CentralPositionAuthority, evaluator: CentralReconciliationEvaluator
) -> None:
    async def _run() -> None:
        sizes = [("500", "250"), ("500", "150"), ("500", "300"), ("0", "0")]
        for long_s, short_s in sizes:
            harness = await _deliver_confirmed(
                authority,
                evaluator,
                primary_side="long",
                position_idx=2,
                long_size=long_s,
                short_size=short_s,
            )
            out = harness.receipt.reconciliation_outcomes[-1]
            assert out.evidence.orders[0].lifecycle == OrderLifecycleState.FILLED

    asyncio.run(_run())


def test_execution_conflict_surfaces_blocker(
    authority: CentralPositionAuthority, evaluator: CentralReconciliationEvaluator
) -> None:
    async def _run() -> None:
        key = _key(idx=2)
        scope = HistoryQueryScope(symbol=_SYM, order_id=_ORDER_ID)
        rows = [
            {"execId": "e1", "orderId": _ORDER_ID, "symbol": _SYM, "execPrice": "1", "execQty": "1"},
            {"execId": "e1", "orderId": _ORDER_ID, "symbol": _SYM, "execPrice": "2", "execQty": "1"},
        ]
        inner = _fake_positions("500", "250")
        inner.execution_list = {
            history_scope_key(scope): TransportEnvelope(
                ok=True,
                payload={"ok": True, "list": rows, "pagination_complete": True},
            )
        }
        harness = await _deliver_confirmed(
            authority,
            evaluator,
            primary_side="long",
            position_idx=2,
            long_size="500",
            short_size="250",
            inner_fake=inner,
            plan=_plan_for_scenario(key, execution=True),
        )
        blockers = harness.receipt.reconciliation_outcomes[-1].evidence.blockers
        assert "execution_history_conflicts" in blockers or "execution_history_incomplete" in blockers
        assert not harness.receipt.reconciliation_outcomes[-1].evidence.rest_complete

    asyncio.run(_run())


def test_stale_trade_generation_skips_authoritative_reconciliation(
    authority: CentralPositionAuthority, evaluator: CentralReconciliationEvaluator
) -> None:
    async def _run() -> None:
        harness = await _deliver_confirmed(
            authority,
            evaluator,
            primary_side="long",
            position_idx=2,
            long_size="500",
            short_size="250",
            trade_generation=25,
        )
        port = harness._recovery_port
        assert port is not None
        ev = harness.receipt.evidence[-1]
        bad_scope = ReconciliationScope(symbol=_SYM, live_setup_id=harness.live_setup_id, trade_generation=24)
        out = await integrate_central_reconciliation_after_evidence(
            evidence=ev,
            recovery_port=port,
            transport=harness.transport,
            scope=bad_scope,
            profile=profile_for_side("long"),
            evaluator=evaluator,
            plan=_plan_for_scenario(_key(idx=2)),
            active_connection_generation=1,
            expected_trade_generation=25,
        )
        assert out.skipped
        assert out.skip_reason == "stale_trade_generation"
        assert "stale_trade_generation" in out.evidence.blockers

    asyncio.run(_run())