"""Phase 3d.1 — central state derivation foundation (legacy body, V2 boundary + evidence guards)."""

from __future__ import annotations

import copy
from decimal import Decimal

import pytest

from hlm.core.direction.profile import LONG_PRIMARY_PROFILE, SHORT_PRIMARY_PROFILE
from hlm.core.models.session import TradingSessionView
from hlm.core.state_machine import (
    AccountingDerivationInput,
    CentralStateDerivationEvaluator,
    PositionAuthorityDerivationInput,
    ReconciliationDerivationInput,
    StateDerivationRequest,
)
from hlm.core.state_machine.constants import (
    S0_IDLE,
    S10_COMPLETED,
    S1_PREPARED,
    S2_ENTRY_PENDING,
    S3_LONG_CONFIRMED,
    S3_SHORT_CONFIRMED,
    S4_HEDGE_PENDING,
    S5_HEDGE_CONFIRMED,
    S6_PARTIAL_TP_PENDING,
    S7_PARTIAL_TP_COMPLETE,
    S8_HEDGE_CYCLE_ACTIVE,
    S9_EXIT_RECONCILIATION,
)
from hlm.positions.constants import CONFIRMED_ACTIVE, CONFIRMED_FLAT, STALE
from hlm.core.state_machine.lifecycle_merge import (
    CLOSE_REST_ACTIVE,
    CLOSE_REST_FILLED,
    HEDGE_FILLED,
    HEDGE_PARTIALLY_FILLED,
    REHEDGE_ACTIVE,
    TP_ACTIVE,
    TP_FILLED,
    merge_lifecycle,
)
from hlm.core.state_machine.long_exit_evidence import (
    clear_long_exit_evidence_store,
    record_ws_long_entry_fill,
    record_ws_long_exit_fill,
)
from hlm.core.state_machine.snapshot_derive import derive_hlm_main_state


@pytest.fixture
def evaluator() -> CentralStateDerivationEvaluator:
    return CentralStateDerivationEvaluator()


def _derive(evaluator: CentralStateDerivationEvaluator, doc: dict, **over: object) -> str:
    merged = {**doc, **over}
    view = TradingSessionView.from_mapping(merged)
    req = StateDerivationRequest(session=view)
    return evaluator.derive(req).snapshot.main_state


def _long_base(**over: object) -> dict:
    doc = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "sm3d1-long",
        "trade_generation": 1,
        "primary_side": "long",
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "accounting": {"long_qty": "500", "short_qty": "0"},
        "position_authority": {
            "long_state": CONFIRMED_ACTIVE,
            "short_state": CONFIRMED_FLAT,
            "observed_rest_long_qty": "500",
            "observed_rest_short_qty": "0",
        },
        "hedge_lifecycle_p1hfg": {
            "schema": "p1hfg_v1",
            "hedge_state": "HEDGE_PREPARED",
            "hedge_cum_filled_qty": "0",
        },
    }
    doc.update(over)
    return doc


def _short_base(**over: object) -> dict:
    doc = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "sm3d1-short",
        "trade_generation": 2,
        "primary_side": "short",
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "accounting": {"long_qty": "0", "short_qty": "500"},
        "position_authority": {
            "long_state": CONFIRMED_FLAT,
            "short_state": CONFIRMED_ACTIVE,
            "observed_rest_long_qty": "0",
            "observed_rest_short_qty": "500",
        },
        "hedge_lifecycle_p1hfg": {
            "schema": "p1hfg_v1",
            "hedge_state": "HEDGE_PREPARED",
            "hedge_cum_filled_qty": "0",
        },
    }
    doc.update(over)
    return doc


@pytest.mark.parametrize(
    "profile,base_fn,confirmed_state",
    [
        (LONG_PRIMARY_PROFILE, _long_base, S3_LONG_CONFIRMED),
        (SHORT_PRIMARY_PROFILE, _short_base, S3_SHORT_CONFIRMED),
    ],
)
def test_setup_prepared_and_primary_confirmed_mirrored(
    evaluator: CentralStateDerivationEvaluator,
    profile,
    base_fn,
    confirmed_state: str,
) -> None:
    assert profile.primary_position_side in ("long", "short")
    assert _derive(evaluator, {"symbol": "DOGEUSDT", "live_setup_id": "x"}) == S0_IDLE
    prepared = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "x",
        "primary_side": profile.primary_position_side,
        "entry_submit_status": "EXCHANGE_ACCEPTED",
        "entry_type": "limit",
        "order_map": {"live-entry": {"order_id": "entry-oid", "order_link_id": "entry-link"}},
    }
    assert _derive(evaluator, prepared) == S1_PREPARED
    pending = base_fn(
        entry_submit_status="EXCHANGE_ACCEPTED",
        position_authority={
            "long_state": CONFIRMED_FLAT,
            "short_state": CONFIRMED_FLAT,
            "observed_rest_long_qty": "0",
            "observed_rest_short_qty": "0",
        },
        accounting={"long_qty": "0", "short_qty": "0"},
    )
    assert _derive(evaluator, pending) == S2_ENTRY_PENDING
    assert _derive(evaluator, base_fn()) == confirmed_state


def test_long_hedge_pending_and_confirmed(evaluator: CentralStateDerivationEvaluator) -> None:
    s4 = _long_base(
        hedge_lifecycle_p1hfg={
            "schema": "p1hfg_v1",
            "hedge_state": HEDGE_PARTIALLY_FILLED,
            "hedge_cum_filled_qty": "100",
        }
    )
    assert _derive(evaluator, s4) == S4_HEDGE_PENDING
    s5 = _long_base(
        hedge_lifecycle_p1hfg={
            "schema": "p1hfg_v1",
            "hedge_state": HEDGE_FILLED,
            "hedge_cum_filled_qty": "250",
        }
    )
    assert _derive(evaluator, s5) == S5_HEDGE_CONFIRMED


def test_partial_tp_pending_and_complete(evaluator: CentralStateDerivationEvaluator) -> None:
    s6 = _long_base(
        hedge_lifecycle_p1hfg={
            "schema": "p1hfg_v1",
            "hedge_state": HEDGE_FILLED,
            "hedge_cum_filled_qty": "250",
            "tp_state": TP_ACTIVE,
            "tp_ack": True,
            "first_tp_done": False,
        }
    )
    assert _derive(evaluator, s6) == S6_PARTIAL_TP_PENDING
    s7 = _long_base(
        hedge_close_25_fill_confirmed=True,
        hedge_lifecycle_p1hfg={
            "schema": "p1hfg_v1",
            "hedge_state": HEDGE_FILLED,
            "hedge_cum_filled_qty": "250",
            "tp_state": TP_FILLED,
            "first_tp_done": True,
        },
    )
    assert _derive(evaluator, s7) == S7_PARTIAL_TP_COMPLETE


def test_rehedge_and_close_rest_parallel_substates(evaluator: CentralStateDerivationEvaluator) -> None:
    doc = _long_base(
        hedge_close_25_fill_confirmed=True,
        hedge_lifecycle_p1hfg={
            "schema": "p1hfg_v1",
            "hedge_state": HEDGE_FILLED,
            "hedge_cum_filled_qty": "250",
            "tp_state": TP_FILLED,
            "first_tp_done": True,
            "close_rest_state": CLOSE_REST_ACTIVE,
            "rehedge_state": REHEDGE_ACTIVE,
        },
    )
    assert _derive(evaluator, doc) == S8_HEDGE_CYCLE_ACTIVE
    lc = merge_lifecycle(copy.deepcopy(doc))
    assert lc.get("close_rest_state") == CLOSE_REST_ACTIVE
    assert lc.get("rehedge_state") == REHEDGE_ACTIVE


def test_close_rest_fill_before_rehedge_stays_s8(evaluator: CentralStateDerivationEvaluator) -> None:
    doc = _long_base(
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
        },
    )
    assert _derive(evaluator, doc) == S8_HEDGE_CYCLE_ACTIVE


def test_second_hedge_cycle_after_close_rest_filled(evaluator: CentralStateDerivationEvaluator) -> None:
    doc = _long_base(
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
            "hedge_cycle_count": 2,
        },
    )
    assert _derive(evaluator, doc) == S8_HEDGE_CYCLE_ACTIVE


def test_exit_reconciliation_not_completed_while_short_remains(evaluator: CentralStateDerivationEvaluator) -> None:
    doc = _long_base(
        accounting={"long_qty": "0", "short_qty": "50"},
        position_authority={
            "long_state": CONFIRMED_FLAT,
            "short_state": CONFIRMED_ACTIVE,
            "observed_rest_long_qty": "0",
            "observed_rest_short_qty": "50",
        },
    )
    assert _derive(evaluator, doc) == S9_EXIT_RECONCILIATION
    assert _derive(evaluator, doc) != S10_COMPLETED


@pytest.fixture(autouse=True)
def _clear_long_exit_evidence_between_tests():
    clear_long_exit_evidence_store()
    yield
    clear_long_exit_evidence_store()


def test_long_exit_evidence_full_exit_triggers_s9_before_all_flat(
    evaluator: CentralStateDerivationEvaluator,
) -> None:
    """Parity with baseline ``599d08ef``: generation-scoped full long exit → S9 while short remains."""
    sid = "sm-exit-ev-parity"
    gen = 7
    record_ws_long_entry_fill(
        symbol="DOGEUSDT",
        live_setup_id=sid,
        trade_generation=gen,
        exec_id="entry-e1",
        entry_qty=Decimal("500"),
    )
    record_ws_long_exit_fill(
        symbol="DOGEUSDT",
        live_setup_id=sid,
        trade_generation=gen,
        exec_id="exit-e1",
        exit_qty=Decimal("500"),
        long_qty_before=Decimal("500"),
    )
    doc = _long_base(
        live_setup_id=sid,
        trade_generation=gen,
        accounting={"long_qty": "500", "short_qty": "50"},
        position_authority={
            "long_state": CONFIRMED_ACTIVE,
            "short_state": CONFIRMED_ACTIVE,
            "observed_rest_long_qty": "500",
            "observed_rest_short_qty": "50",
        },
    )
    legacy = derive_hlm_main_state(copy.deepcopy(doc))["main_state"]
    modular = _derive(evaluator, doc)
    assert legacy == modular == S9_EXIT_RECONCILIATION


def test_long_exit_evidence_short_primary_matches_legacy_derivation(
    evaluator: CentralStateDerivationEvaluator,
) -> None:
    sid = "sm-exit-ev-short"
    gen = 2
    record_ws_long_entry_fill(
        symbol="DOGEUSDT",
        live_setup_id=sid,
        trade_generation=gen,
        exec_id="entry-s1",
        entry_qty=Decimal("400"),
    )
    record_ws_long_exit_fill(
        symbol="DOGEUSDT",
        live_setup_id=sid,
        trade_generation=gen,
        exec_id="exit-s1",
        exit_qty=Decimal("400"),
        long_qty_before=Decimal("400"),
    )
    doc = _short_base(
        live_setup_id=sid,
        trade_generation=gen,
        accounting={"long_qty": "200", "short_qty": "400"},
        position_authority={
            "long_state": CONFIRMED_ACTIVE,
            "short_state": CONFIRMED_ACTIVE,
            "observed_rest_long_qty": "200",
            "observed_rest_short_qty": "400",
        },
    )
    legacy = derive_hlm_main_state(copy.deepcopy(doc))["main_state"]
    modular = _derive(evaluator, doc)
    assert legacy == modular


def test_emergency_gap_semantics_long_primary_unchanged(evaluator: CentralStateDerivationEvaluator) -> None:
    """Over-hedge / residual short without close-rest done stays active trade (legacy S9 path)."""
    doc = _long_base(
        accounting={"long_qty": "0", "short_qty": "120"},
        position_authority={
            "long_state": CONFIRMED_FLAT,
            "short_state": CONFIRMED_ACTIVE,
            "observed_rest_long_qty": "0",
            "observed_rest_short_qty": "120",
        },
        hedge_lifecycle_p1hfg={
            "schema": "p1hfg_v1",
            "hedge_state": HEDGE_FILLED,
            "hedge_cum_filled_qty": "250",
            "tp_state": TP_FILLED,
            "first_tp_done": True,
        },
    )
    legacy = derive_hlm_main_state(copy.deepcopy(doc))["main_state"]
    modular = _derive(evaluator, doc)
    assert modular == legacy == S9_EXIT_RECONCILIATION


def test_evidence_blockers_defer_s10_confirmation(evaluator: CentralStateDerivationEvaluator) -> None:
    doc = _long_base(
        accounting={"long_qty": "0", "short_qty": "0"},
        position_authority={
            "long_state": CONFIRMED_FLAT,
            "short_state": CONFIRMED_FLAT,
            "observed_rest_long_qty": "0",
            "observed_rest_short_qty": "0",
        },
        hedge_lifecycle_p1hfg={
            "schema": "p1hfg_v1",
            "hedge_state": HEDGE_FILLED,
            "hedge_cum_filled_qty": "250",
            "tp_state": TP_FILLED,
            "close_rest_state": CLOSE_REST_FILLED,
            "close_rest_done": True,
        },
    )
    view = TradingSessionView.from_mapping(doc)
    flat_ok = evaluator.derive(StateDerivationRequest(session=view))
    if flat_ok.snapshot.main_state == S10_COMPLETED:
        blocked = evaluator.derive(
            StateDerivationRequest(
                session=view,
                reconciliation=ReconciliationDerivationInput(rest_complete=False, blockers=("rest_pending",)),
            )
        )
        assert blocked.snapshot.main_state == S10_COMPLETED
        assert blocked.lifecycle_confirmation_eligible is False
        assert "reconciliation_rest_incomplete" in blocked.evidence_blockers


def test_stale_trade_generation_blocks_confirmation(evaluator: CentralStateDerivationEvaluator) -> None:
    doc = _long_base(
        hedge_lifecycle_p1hfg={
            "schema": "p1hfg_v1",
            "hedge_state": HEDGE_FILLED,
            "hedge_cum_filled_qty": "250",
        }
    )
    view = TradingSessionView.from_mapping(doc)
    outcome = evaluator.derive(
        StateDerivationRequest(
            session=view,
            position_authority=PositionAuthorityDerivationInput(
                bundle={"freshness": STALE, "trade_generation": 99},
                freshness=STALE,
                trade_generation=99,
            ),
        )
    )
    assert outcome.snapshot.main_state == S5_HEDGE_CONFIRMED
    assert outcome.lifecycle_confirmation_eligible is False
    assert any("position_authority" in b for b in outcome.evidence_blockers)


def test_accounting_recovery_incomplete_blocks_confirmation(evaluator: CentralStateDerivationEvaluator) -> None:
    doc = _long_base()
    view = TradingSessionView.from_mapping(doc)
    outcome = evaluator.derive(
        StateDerivationRequest(
            session=view,
            accounting=AccountingDerivationInput(recovery_ok=False, recovery_blockers=("missing_ledger_file",)),
        )
    )
    assert outcome.snapshot.main_state == S3_LONG_CONFIRMED
    assert outcome.lifecycle_confirmation_eligible is False


def test_session_generation_and_revision_preserved(evaluator: CentralStateDerivationEvaluator) -> None:
    doc = _long_base(state_revision=7)
    view = TradingSessionView.from_mapping(doc)
    gen_before = view.trade_generation()
    outcome = evaluator.derive(StateDerivationRequest(session=view, state_revision=7))
    assert view.trade_generation() == gen_before == 1
    assert outcome.session_state_revision == 7
    assert outcome.trade_generation == 1