"""Phase 3a.2 — CentralExecutionPort ↔ CentralOrderOperations adapter (fake OM / dry-run)."""

from __future__ import annotations

import json
from typing import Any

import pytest

from hlm.core.direction import LONG_PRIMARY_PROFILE, SHORT_PRIMARY_PROFILE, profile_for_primary_side
from hlm.core.direction.models import PrimarySide
from hlm.execution import (
    AUTH_SETUP_MISMATCH,
    AUTH_STALE_TRADE_GENERATION,
    AuthorizationContext,
    CanonicalOrderOperationsTransport,
    CentralExecutionPort,
    ExecutionOutcomePhase,
    ExecutionSessionBinding,
    OperationIdentity,
    build_cancel,
    build_hedge_reduce_only_close,
    build_hedge_stop_market_open,
    build_primary_market_open,
    build_rehedge_trigger_amend,
)
from hlm.execution.canonical_ops_routing import create_request_to_legacy_prep
from order_engine.operations_v1 import CentralOrderOperations

from research_charts.hlm_central_order_ops_bridge_v1 import dispatch_prepared_order
from research_charts.hlm_canonical_order_manager_v1 import load_canonical_order_manager_stub
from research_charts.hlm_order_ownership_v1 import order_belongs_to_setup


def _dry_ops() -> CentralOrderOperations:
    return CentralOrderOperations(load_canonical_order_manager_stub(), dry_run=True)


def _authorized(*, short: bool = False) -> AuthorizationContext:
    return AuthorizationContext(
        coordinator_trading_authorized=True,
        exchange_writes_allowed=True,
        real_execution_armed=True,
        short_primary_real_permitted=short,
    )


def _ident(*, setup: str = "setup-a", gen: int = 3, link: str = "h:deadbeef:g3") -> OperationIdentity:
    return OperationIdentity.new(setup_id=setup, trade_generation=gen, order_link_id=link)


def _norm_body(body: dict[str, Any] | None) -> dict[str, Any]:
    if not body:
        return {}
    out = dict(body)
    for key in ("qty", "triggerPrice", "price"):
        if key in out:
            out[key] = str(out[key])
    return out


def _payload_from_adapter(ops: CentralOrderOperations, request) -> dict[str, Any]:
    transport = CanonicalOrderOperationsTransport(ops)
    raw = transport.create_order(request)
    assert raw.extra.get("request_body") or raw.dry_run
    return _norm_body(raw.extra.get("request_body") or {})


def _payload_from_legacy(ops: CentralOrderOperations, request) -> dict[str, Any]:
    prep = create_request_to_legacy_prep(request)
    res = dispatch_prepared_order(
        ops,
        prep=prep,
        symbol=request.symbol,
        order_link_id=str(prep.get("order_link_id") or ""),
    )
    return _norm_body(res.request_body)


class FakeBybitOrderManager:
    """Minimal OM for non-dry-run adapter tests (no network)."""

    last_post_error: dict[str, Any] = {}

    def __init__(self, behavior: str = "success") -> None:
        self.behavior = behavior
        self.posts: list[tuple[str, str]] = []
        self.cancelled: list[str] = []

    def _post(self, path: str, payload_json: str) -> dict[str, Any] | None:
        self.posts.append((path, payload_json))
        if self.behavior == "ambiguous":
            self.last_post_error = {"error": "timeout"}
            return None
        if self.behavior == "reject":
            return {"retCode": 10001, "retMsg": "insufficient"}
        return {"retCode": 0, "result": {"orderId": "ex-oid-99"}}

    def cancel_order(self, order_id: str, *, symbol: str) -> bool:
        self.cancelled.append(order_id)
        return self.behavior != "reject"

    def place_market_order(
        self,
        *,
        symbol: str,
        side: str,
        qty: float,
        price: float | None,
        position_idx: int,
        order_link_id: str | None = None,
    ) -> dict[str, Any] | None:
        if self.behavior == "ambiguous":
            self.last_post_error = {"error": "timeout"}
            return None
        if self.behavior == "reject":
            return {"retCode": 10001, "retMsg": "insufficient"}
        return {"retCode": 0, "result": {"orderId": "ex-oid-99"}}


@pytest.mark.parametrize("profile", [LONG_PRIMARY_PROFILE, SHORT_PRIMARY_PROFILE])
def test_payload_equivalence_primary_open(profile) -> None:
    ops = _dry_ops()
    ident = _ident()
    req = build_primary_market_open(profile, symbol="DOGEUSDT", qty="100", identity=ident, order_link_id=ident.order_link_id)
    assert _payload_from_adapter(ops, req) == _payload_from_legacy(ops, req)


@pytest.mark.parametrize("profile", [LONG_PRIMARY_PROFILE, SHORT_PRIMARY_PROFILE])
def test_payload_equivalence_hedge_open(profile) -> None:
    ops = _dry_ops()
    ident = _ident()
    req = build_hedge_stop_market_open(
        profile, symbol="DOGEUSDT", qty="50", trigger_price="0.12", identity=ident, order_link_id=ident.order_link_id
    )
    assert _payload_from_adapter(ops, req) == _payload_from_legacy(ops, req)


def test_payload_equivalence_partial_hedge_close() -> None:
    ops = _dry_ops()
    ident = _ident()
    req = build_hedge_reduce_only_close(
        LONG_PRIMARY_PROFILE,
        symbol="DOGEUSDT",
        qty="25",
        trigger_price="0.11",
        identity=ident,
        order_link_id=ident.order_link_id,
    )
    assert _payload_from_adapter(ops, req) == _payload_from_legacy(ops, req)


@pytest.mark.parametrize("side", [PrimarySide.LONG, PrimarySide.SHORT])
def test_integrated_mirrored_flows_dry_run(side) -> None:
    profile = profile_for_primary_side(side)
    ops = _dry_ops()
    port = CentralExecutionPort(CanonicalOrderOperationsTransport(ops))
    ident = _ident()
    auth = _authorized(short=side == PrimarySide.SHORT)

    create = port.create_order(
        build_primary_market_open(profile, symbol="DOGEUSDT", qty="10", identity=ident, order_link_id=ident.order_link_id),
        authorization=auth,
    )
    assert create.phase == ExecutionOutcomePhase.ACK_ACCEPTED
    assert create.dry_run
    assert not create.exchange_acknowledged

    hedge = port.create_order(
        build_hedge_stop_market_open(
            profile, symbol="DOGEUSDT", qty="5", trigger_price="0.1", identity=ident, order_link_id=ident.order_link_id
        ),
        authorization=auth,
    )
    assert hedge.dry_run

    amend = port.amend_order(
        build_rehedge_trigger_amend(
            profile,
            symbol="DOGEUSDT",
            order_id="order-stable-1",
            trigger_price="0.09",
            identity=ident,
        ),
        authorization=auth,
    )
    assert amend.dry_run
    body = amend.endpoint
    assert "/v5/order/amend" in body or amend.canonical_function

    cancel = port.cancel_order(
        build_cancel(profile, symbol="DOGEUSDT", order_id="order-stable-1", identity=ident),
        authorization=auth,
    )
    assert cancel.dry_run


def test_amend_preserves_order_id_never_create() -> None:
    fake = FakeBybitOrderManager("success")
    ops = CentralOrderOperations(fake, dry_run=False)
    port = CentralExecutionPort(CanonicalOrderOperationsTransport(ops))
    ident = _ident()
    req = build_rehedge_trigger_amend(
        LONG_PRIMARY_PROFILE,
        symbol="DOGEUSDT",
        order_id="stable-order-id",
        trigger_price="0.08",
        identity=ident,
    )
    result = port.amend_order(req, authorization=_authorized())
    assert result.order_id == "ex-oid-99"
    assert len(fake.posts) == 1
    path, payload_json = fake.posts[0]
    assert path == "/v5/order/amend"
    payload = json.loads(payload_json)
    assert payload["orderId"] == "stable-order-id"
    assert "qty" not in payload or payload.get("qty") in (None, "")


def test_amend_missing_order_id_pre_submission_reject() -> None:
    ops = _dry_ops()
    port = CentralExecutionPort(CanonicalOrderOperationsTransport(ops))
    ident = _ident()
    req = build_rehedge_trigger_amend(
        LONG_PRIMARY_PROFILE,
        symbol="DOGEUSDT",
        order_id="",
        trigger_price="0.08",
        identity=ident,
    )
    result = port.amend_order(req, authorization=_authorized())
    assert result.phase == ExecutionOutcomePhase.TRANSPORT_REJECTED
    assert not result.exchange_acknowledged


def test_fake_exchange_rejection_and_ambiguous() -> None:
    ident = _ident()
    req = build_primary_market_open(LONG_PRIMARY_PROFILE, symbol="DOGEUSDT", qty="1", identity=ident)

    reject_ops = CentralOrderOperations(FakeBybitOrderManager("reject"), dry_run=False)
    reject_res = CentralExecutionPort(CanonicalOrderOperationsTransport(reject_ops)).create_order(
        req, authorization=_authorized()
    )
    assert reject_res.phase == ExecutionOutcomePhase.EXCHANGE_REJECTED
    assert not reject_res.exchange_acknowledged

    ambig_ops = CentralOrderOperations(FakeBybitOrderManager("ambiguous"), dry_run=False)
    ambig_res = CentralExecutionPort(CanonicalOrderOperationsTransport(ambig_ops)).create_order(
        req, authorization=_authorized()
    )
    assert ambig_res.phase == ExecutionOutcomePhase.ACK_AMBIGUOUS
    assert not ambig_res.exchange_acknowledged


def test_session_binding_blocks_transport() -> None:
    ops = _dry_ops()
    port = CentralExecutionPort(
        CanonicalOrderOperationsTransport(ops),
        session=ExecutionSessionBinding(active_setup_id="setup-a", active_trade_generation=3),
    )
    stale_gen = _ident(gen=2)
    req = build_primary_market_open(LONG_PRIMARY_PROFILE, symbol="X", qty="1", identity=stale_gen)
    result = port.create_order(req, authorization=_authorized())
    assert result.authorization_rejection == AUTH_STALE_TRADE_GENERATION

    wrong_setup = _ident(setup="other")
    result2 = port.create_order(
        build_primary_market_open(LONG_PRIMARY_PROFILE, symbol="X", qty="1", identity=wrong_setup),
        authorization=_authorized(),
    )
    assert result2.authorization_rejection == AUTH_SETUP_MISMATCH


def test_order_link_ownership_blocks_transport() -> None:
    ops = _dry_ops()
    port = CentralExecutionPort(
        CanonicalOrderOperationsTransport(ops),
        session=ExecutionSessionBinding(active_setup_id="setup-a", active_trade_generation=3),
        order_link_belongs_to_setup=order_belongs_to_setup,
    )
    foreign = _ident(link="h:notowned:g3")
    result = port.create_order(
        build_primary_market_open(LONG_PRIMARY_PROFILE, symbol="X", qty="1", identity=foreign, order_link_id=foreign.order_link_id),
        authorization=_authorized(),
    )
    assert result.phase == ExecutionOutcomePhase.AUTHORIZATION_REJECTED
    assert result.authorization_rejection == "foreign_order_link_id"


def test_short_primary_still_blocked_at_v2_auth() -> None:
    ops = _dry_ops()
    port = CentralExecutionPort(CanonicalOrderOperationsTransport(ops))
    ident = _ident()
    result = port.create_order(
        build_primary_market_open(SHORT_PRIMARY_PROFILE, symbol="X", qty="1", identity=ident),
        authorization=_authorized(short=False),
    )
    assert result.authorization_rejection == "short_primary_real_blocked"