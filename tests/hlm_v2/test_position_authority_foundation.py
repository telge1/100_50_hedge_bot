"""Phase 3b.1 central position authority — deterministic scenarios."""

from __future__ import annotations

from decimal import Decimal

import pytest

from hlm.core.direction.profile import LONG_PRIMARY_PROFILE, SHORT_PRIMARY_PROFILE
from hlm.exchange.bybit.rest.models import ExchangeReadOutcome, PositionLegSnapshot, PositionsReadResult
from hlm.positions import (
    CONFIRMED_ACTIVE,
    CONFIRMED_FLAT,
    CentralPositionAuthority,
    EvidenceScope,
    READ_FAILED,
    STALE,
    UNKNOWN,
    current_evidence_usable,
    is_rest_confirmed_flat,
    leg_trust_for_exit,
    role_quantities_from_bundle,
    safe_leg_qty,
    safe_leg_state,
)

SCOPE = EvidenceScope(symbol="DOGEUSDT", live_setup_id="hlm-doge-test-live", trade_generation=1)
SCOPE_TG25 = EvidenceScope(symbol="DOGEUSDT", live_setup_id="p5-coord-live", trade_generation=25)


@pytest.fixture
def authority() -> CentralPositionAuthority:
    pa = CentralPositionAuthority()
    pa.clear()
    yield pa
    pa.clear()


def _ok_rec_list(*rows: dict) -> dict:
    return {"ok": True, "positions": list(rows), "positions_read": {"ok": True, "transport_status": "success"}}


def _row(idx: int, size: str, sym: str = "DOGEUSDT") -> dict:
    return {"symbol": sym, "positionIdx": idx, "size": size, "avgPrice": "0.1", "side": "Buy" if idx == 1 else "Sell"}


def test_long_primary_500_short_hedge_250(authority: CentralPositionAuthority) -> None:
    rec = _ok_rec_list(_row(1, "500"), _row(2, "250"))
    bundle = authority.ingest_rest_reconcile(scope=SCOPE, reconcile=rec)
    roles = role_quantities_from_bundle(bundle, LONG_PRIMARY_PROFILE)
    assert Decimal(bundle["current_long_qty"]) == Decimal("500")
    assert Decimal(bundle["current_short_qty"]) == Decimal("250")
    assert bundle["long_state"] == CONFIRMED_ACTIVE
    assert bundle["short_state"] == CONFIRMED_ACTIVE
    assert roles.primary_qty == Decimal("500")
    assert roles.hedge_qty == Decimal("250")


def test_mirrored_short_primary(authority: CentralPositionAuthority) -> None:
    rec = _ok_rec_list(_row(2, "400"), _row(1, "200"))
    scope = EvidenceScope(symbol="DOGEUSDT", live_setup_id="short-primary-live", trade_generation=3)
    bundle = authority.ingest_rest_reconcile(scope=scope, reconcile=rec)
    roles = role_quantities_from_bundle(bundle, SHORT_PRIMARY_PROFILE)
    assert roles.primary_qty == Decimal("400")
    assert roles.hedge_qty == Decimal("200")
    assert bundle["short_state"] == CONFIRMED_ACTIVE
    assert bundle["long_state"] == CONFIRMED_ACTIVE


def test_confirmed_flat(authority: CentralPositionAuthority) -> None:
    rec = _ok_rec_list()
    bundle = authority.ingest_rest_reconcile(scope=SCOPE, reconcile=rec)
    assert bundle["long_state"] == CONFIRMED_FLAT
    assert bundle["short_state"] == CONFIRMED_FLAT
    assert is_rest_confirmed_flat(bundle, leg="long")
    assert is_rest_confirmed_flat(bundle, leg="short")


def test_partial_position_reduction(authority: CentralPositionAuthority) -> None:
    authority.ingest_rest_reconcile(
        scope=SCOPE,
        reconcile=_ok_rec_list(_row(1, "500")),
        observation_timestamp=1000.0,
        receive_timestamp=1000.0,
    )
    reduced = authority.ingest_rest_reconcile(
        scope=SCOPE,
        reconcile=_ok_rec_list(_row(1, "300")),
        observation_timestamp=2000.0,
        receive_timestamp=2000.0,
    )
    assert Decimal(reduced["current_long_qty"]) == Decimal("300")
    assert reduced["long_state"] == CONFIRMED_ACTIVE


def test_rest_failure_retains_last_confirmed_not_flat(authority: CentralPositionAuthority) -> None:
    authority.ingest_rest_reconcile(scope=SCOPE, reconcile=_ok_rec_list(_row(1, "500")))
    fail = {
        "ok": False,
        "reason": "http_error",
        "positions": None,
        "positions_read": {"ok": False, "transport_status": "http_error"},
    }
    stale_view = authority.ingest_rest_reconcile(scope=SCOPE, reconcile=fail)
    assert stale_view["current_long_qty"] is None
    assert Decimal(stale_view["last_confirmed_long_qty"]) == Decimal("500")
    assert stale_view["long_state"] == STALE
    stored = authority.read_bundle(SCOPE)
    assert stored is not None
    assert Decimal(stored["current_long_qty"]) == Decimal("500")
    assert stored["freshness"] == "fresh"


def test_incomplete_evidence_never_establishes_flat(authority: CentralPositionAuthority) -> None:
    bad = {"ok": True, "positions": [{"symbol": "DOGEUSDT", "positionIdx": "x", "size": "1"}]}
    bundle = authority.ingest_rest_reconcile(scope=SCOPE, reconcile=bad)
    assert bundle["long_state"] == READ_FAILED
    assert bundle["current_long_qty"] is None
    assert authority.read_bundle(SCOPE) is None


def test_stale_generation_isolated_store(authority: CentralPositionAuthority) -> None:
    scope_old = EvidenceScope(symbol="DOGEUSDT", live_setup_id="p5-coord-live", trade_generation=24)
    scope_new = EvidenceScope(symbol="DOGEUSDT", live_setup_id="p5-coord-live", trade_generation=25)
    authority.ingest_rest_reconcile(scope=scope_old, reconcile=_ok_rec_list(_row(1, "100")))
    authority.ingest_rest_reconcile(scope=scope_new, reconcile=_ok_rec_list(_row(1, "500")))
    old_bundle = authority.read_bundle(scope_old)
    new_bundle = authority.read_bundle(scope_new)
    assert old_bundle is not None and Decimal(old_bundle["current_long_qty"]) == Decimal("100")
    assert new_bundle is not None and Decimal(new_bundle["current_long_qty"]) == Decimal("500")


def test_out_of_order_observation_rejected(authority: CentralPositionAuthority) -> None:
    authority.ingest_rest_reconcile(
        scope=SCOPE,
        reconcile=_ok_rec_list(_row(1, "500")),
        observation_timestamp=3000.0,
    )
    regressed = authority.ingest_rest_reconcile(
        scope=SCOPE,
        reconcile=_ok_rec_list(_row(1, "0")),
        observation_timestamp=1000.0,
    )
    assert regressed["reason"] == "rest_snapshot_timestamp_regression"
    assert Decimal(regressed["current_long_qty"]) == Decimal("500")
    stored = authority.read_bundle(SCOPE)
    assert stored is not None and Decimal(stored["current_long_qty"]) == Decimal("500")


def test_confirmed_active_then_stale_flat_evidence(authority: CentralPositionAuthority) -> None:
    authority.ingest_rest_reconcile(
        scope=SCOPE,
        reconcile=_ok_rec_list(_row(1, "500")),
        observation_timestamp=5000.0,
    )
    fail_flat = {
        "ok": False,
        "positions": None,
        "positions_read": {"ok": False, "transport_status": "timeout"},
    }
    view = authority.ingest_rest_reconcile(scope=SCOPE, reconcile=fail_flat)
    assert view["long_state"] == STALE
    assert view["current_long_qty"] is None
    assert not is_rest_confirmed_flat(view, leg="long")
    assert not leg_trust_for_exit(view, leg="long")


def test_defensive_snapshot_access(authority: CentralPositionAuthority) -> None:
    assert safe_leg_qty(None, leg="long") is None
    assert safe_leg_state(None, leg="short") == UNKNOWN
    assert not current_evidence_usable(None)
    bundle = authority.ingest_rest_reconcile(scope=SCOPE, reconcile=_ok_rec_list(_row(1, "1")))
    assert current_evidence_usable(bundle)
    assert safe_leg_qty(bundle, leg="long") == bundle["current_long_qty"]


def test_positions_read_result_v2_path(authority: CentralPositionAuthority) -> None:
    result = PositionsReadResult(
        outcome=ExchangeReadOutcome.SUCCESS,
        symbol="DOGEUSDT",
        long_legs=(
            PositionLegSnapshot(
                symbol="DOGEUSDT",
                position_idx=1,
                side="Buy",
                size="500",
                avg_price="0.1",
                mark_price="0.11",
                liq_price="0",
                position_status="Normal",
                is_reduce_only=False,
                leverage="5",
            ),
        ),
        short_legs=(),
        transport_status="success",
        data_validity="valid",
    )
    bundle = authority.ingest_positions_read_result(scope=SCOPE, result=result)
    assert Decimal(bundle["current_long_qty"]) == Decimal("500")
    assert bundle["short_state"] == CONFIRMED_FLAT


def test_tg25_generation_scope_regression_inspection(authority: CentralPositionAuthority) -> None:
    """TG25-shaped scope: store isolation + failed REST must not flatten confirmed primary."""
    authority.ingest_rest_reconcile(scope=SCOPE_TG25, reconcile=_ok_rec_list(_row(1, "500")))
    fail = {"ok": False, "positions": None, "positions_read": {"ok": False, "transport_status": "http_error"}}
    view = authority.ingest_rest_reconcile(scope=SCOPE_TG25, reconcile=fail)
    assert view["long_state"] == STALE
    stored = authority.read_bundle(SCOPE_TG25)
    assert stored is not None and Decimal(stored["last_confirmed_long_qty"]) == Decimal("500")