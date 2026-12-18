"""Phase 3e.1 — central trading manager decision foundation."""

from __future__ import annotations

import time
from decimal import Decimal

import pytest

from hlm.core.direction import HlmHedgeValidationError
from hlm.core.direction.profile import LONG_PRIMARY_PROFILE, SHORT_PRIMARY_PROFILE, profile_for_side
from hlm.core.models.session import TradingSessionView
from hlm.core.models.trading_state_view import CentralTradingStateView
from hlm.core.state_machine.constants import (
    S3_LONG_CONFIRMED,
    S3_SHORT_CONFIRMED,
    S5_HEDGE_CONFIRMED,
    S6_PARTIAL_TP_PENDING,
    S7_PARTIAL_TP_COMPLETE,
    S8_HEDGE_CYCLE_ACTIVE,
)
from hlm.core.trading_manager import CentralTradingManagerEvaluator, TradingDecisionRequest
from hlm.positions.constants import CONFIRMED_ACTIVE, CONFIRMED_FLAT
from research_charts.hlm_hedge_lifecycle_v1 import (
    CLOSE_REST_ACTIVE,
    CLOSE_REST_FILLED,
    HEDGE_FILLED,
    HEDGE_PREPARED,
    REHEDGE_ACTIVE,
    TP_ACTIVE,
    TP_FILLED,
)
from hlm.core.trading_manager.coordinator_evaluate import (
    ACTION_CLOSE_REST_CANCEL,
    ACTION_CLOSE_REST_QTY_AMEND,
    ACTION_DYNAMIC_BE_EXIT_SYNC,
    ACTION_HEDGE_CLOSE_25,
    ACTION_HEDGE_CLOSE_REST,
    ACTION_HEDGE_OPEN_50,
    ACTION_RE_HEDGE_50,
    evaluate_trade_coordinator,
)

_SYM = "DOGEUSDT"
_LIVE = "tm3e1-live"


def _session(**over: object) -> dict:
    base = {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "trade_generation": 1,
        "real_session_active": True,
        "state_revision": 1,
        "accounting": {"long_qty": "500", "short_qty": "0"},
        "position_authority": {
            "source": "rest_position_snapshot",
            "data_validity": "valid",
            "freshness": "fresh",
            "long_state": CONFIRMED_ACTIVE,
            "short_state": CONFIRMED_FLAT,
            "observed_rest_long_qty": "500",
            "observed_rest_short_qty": "0",
            "snapshot_timestamp": time.time(),
        },
        "hedge_lifecycle_p1hfg": {
            "schema": "p1hfg_v1",
            "hedge_state": HEDGE_PREPARED,
            "hedge_cum_filled_qty": "0",
        },
    }
    base.update(over)
    return base


def _preview(*, primary_side: str = "long") -> dict:
    hedge_dir = "down" if primary_side == "long" else "up"
    tp_dir = "up"
    return {
        "symbol": _SYM,
        "revision": 1,
        "live_setup_id": _LIVE,
        "primary_side": primary_side,
        "strategy": {"planned_long_qty": "500", "preparation_mode": "full_hedge"},
        "action_lines": [
            {
                "hedge_action": "hedge_open_50",
                "live_line_ref": "hedge-50",
                "trigger_direction": hedge_dir,
                "trigger_price_exchange": "0.1010",
            },
            {
                "hedge_action": "hedge_close_25",
                "live_line_ref": "hedge-25",
                "trigger_direction": tp_dir,
                "trigger_price_exchange": "0.1020",
            },
            {
                "hedge_action": "re_hedge_50",
                "live_line_ref": "rehedge-50",
                "trigger_direction": hedge_dir,
                "trigger_price_exchange": "0.1040",
            },
            {
                "hedge_action": "hedge_close_rest",
                "live_line_ref": "close-rest",
                "trigger_direction": "up" if primary_side == "long" else "down",
                "trigger_price_exchange": "0.1030",
            },
            {
                "hedge_action": "primary_entry",
                "live_line_ref": "live-entry",
                "limit_price_exchange": "0.1000",
            },
        ],
    }


def _view(**over: object) -> CentralTradingStateView:
    base = dict(
        symbol=_SYM,
        live_setup_id=_LIVE,
        trade_generation=1,
        primary_side="long",
        main_state=S3_LONG_CONFIRMED,
        state_revision=1,
        correlation_id="corr-tm-1",
        lifecycle_confirmation_eligible=True,
        evidence_blockers=(),
        scope_alignment_blockers=(),
    )
    base.update(over)
    return CentralTradingStateView(**base)  # type: ignore[arg-type]


def _decide(doc: dict, view: CentralTradingStateView, *, preview: dict | None = None, prior: frozenset[str] = frozenset()):
    profile = profile_for_side(view.primary_side)
    return CentralTradingManagerEvaluator().decide(
        TradingDecisionRequest(
            state_view=view,
            session=TradingSessionView.from_mapping(doc),
            direction_profile=profile,
            preview=preview,
            prior_operation_keys=prior,
        )
    )


def _coord_allowed(doc: dict, *, preview: dict | None = None) -> set[str]:
    out = evaluate_trade_coordinator(
        session_doc=doc,
        symbol=_SYM,
        live_setup_id=_LIVE,
        open_orders=[],
        preview=preview,
    )
    return {str(x.get("action")) for x in out.get("allowed_actions") or []}


@pytest.fixture
def tm() -> CentralTradingManagerEvaluator:
    return CentralTradingManagerEvaluator()


@pytest.mark.parametrize(
    "primary,profile,confirmed",
    [
        ("long", LONG_PRIMARY_PROFILE, S3_LONG_CONFIRMED),
        ("short", SHORT_PRIMARY_PROFILE, S3_SHORT_CONFIRMED),
    ],
)
def test_mirrored_primary_confirmed_initial_hedge(
    tm: CentralTradingManagerEvaluator, primary: str, profile, confirmed: str
) -> None:
    if primary == "short":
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
            hlm_main_state=confirmed,
        )
    else:
        doc = _session(hlm_main_state=confirmed)
    preview = _preview(primary_side=primary)
    view = _view(primary_side=primary, main_state=confirmed)
    out = tm.decide(
        TradingDecisionRequest(
            state_view=view,
            session=TradingSessionView.from_mapping(doc),
            direction_profile=profile,
            preview=preview,
        )
    )
    assert out.execution_authorization_eligible is False
    assert ACTION_HEDGE_OPEN_50 in {i.action for i in out.intents}
    assert out.primary_action == ACTION_HEDGE_OPEN_50
    assert _coord_allowed(doc, preview=preview) >= {i.action for i in out.intents}


def test_hedge_confirmed_partial_tp_eligibility(tm: CentralTradingManagerEvaluator) -> None:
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
            "hedge_state": HEDGE_FILLED,
            "hedge_cum_filled_qty": "250",
        },
    )
    view = _view(main_state=S5_HEDGE_CONFIRMED)
    out = _decide(doc, view, preview=_preview())
    assert ACTION_HEDGE_CLOSE_25 in {i.action for i in out.intents}


def test_partial_tp_confirmed_rehedge_and_close_rest(tm: CentralTradingManagerEvaluator) -> None:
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
    view = _view(main_state=S8_HEDGE_CYCLE_ACTIVE)
    out = _decide(doc, view, preview=_preview())
    allowed = {i.action for i in out.intents}
    parallel_close_rest = {
        ACTION_RE_HEDGE_50,
        ACTION_HEDGE_CLOSE_REST,
        ACTION_CLOSE_REST_CANCEL,
        ACTION_CLOSE_REST_QTY_AMEND,
    }
    assert allowed & parallel_close_rest
    assert _coord_allowed(doc, preview=_preview()) >= allowed


def test_close_rest_active_qty_amend_intent(tm: CentralTradingManagerEvaluator) -> None:
    doc = _session(
        accounting={"long_qty": "500", "short_qty": "100"},
        position_authority={
            "source": "rest_position_snapshot",
            "data_validity": "valid",
            "freshness": "fresh",
            "long_state": CONFIRMED_ACTIVE,
            "short_state": CONFIRMED_ACTIVE,
            "observed_rest_long_qty": "500",
            "observed_rest_short_qty": "100",
            "snapshot_timestamp": time.time(),
        },
        hedge_lifecycle_p1hfg={
            "schema": "p1hfg_v1",
            "hedge_state": HEDGE_FILLED,
            "hedge_cum_filled_qty": "250",
            "tp_state": TP_FILLED,
            "first_tp_done": True,
            "close_rest_state": CLOSE_REST_ACTIVE,
        },
    )
    view = _view(main_state=S8_HEDGE_CYCLE_ACTIVE)
    out = _decide(doc, view, preview=_preview())
    assert ACTION_CLOSE_REST_QTY_AMEND in {i.action for i in out.intents}


def test_dynamic_be_exit_intent(tm: CentralTradingManagerEvaluator) -> None:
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
            "hedge_state": HEDGE_FILLED,
            "hedge_cum_filled_qty": "250",
            "tp_state": TP_FILLED,
            "first_tp_done": True,
        },
        dynamic_be_exit_armed=True,
        dynamic_be_exit_enabled=True,
    )
    view = _view(main_state=S7_PARTIAL_TP_COMPLETE)
    out = _decide(doc, view, preview=_preview())
    assert ACTION_DYNAMIC_BE_EXIT_SYNC in {i.action for i in out.intents}
    assert any(i.strategy_family == "dynamic_be" for i in out.intents)


def test_g1_short_remainder_intent_in_exit_path(tm: CentralTradingManagerEvaluator) -> None:
    doc = _session(
        accounting={"long_qty": "0", "short_qty": "50"},
        position_authority={
            "source": "rest_position_snapshot",
            "data_validity": "valid",
            "freshness": "fresh",
            "long_state": CONFIRMED_FLAT,
            "short_state": CONFIRMED_ACTIVE,
            "observed_rest_long_qty": "0",
            "observed_rest_short_qty": "50",
            "snapshot_timestamp": time.time(),
        },
    )
    from hlm.core.state_machine.constants import S9_EXIT_RECONCILIATION

    view = _view(main_state=S9_EXIT_RECONCILIATION)
    out = _decide(doc, view, preview=_preview())
    assert any(i.strategy_family == "G1" for i in out.intents)


def test_evidence_not_ready_emits_no_intents(tm: CentralTradingManagerEvaluator) -> None:
    doc = _session()
    view = _view(lifecycle_confirmation_eligible=False, evidence_blockers=("reconciliation_rest_incomplete",))
    out = _decide(doc, view, preview=_preview())
    assert out.intents == ()
    assert out.execution_authorization_eligible is False
    assert out.primary_action == "WAIT"


def test_repeated_snapshot_dedupes_intents(tm: CentralTradingManagerEvaluator) -> None:
    doc = _session(hlm_main_state=S3_LONG_CONFIRMED)
    preview = _preview()
    view = _view(main_state=S3_LONG_CONFIRMED, correlation_id="corr-dedupe-a")
    first = _decide(doc, view, preview=preview)
    assert first.intents
    prior = frozenset(i.operation_key for i in first.intents)
    view2 = _view(main_state=S3_LONG_CONFIRMED, correlation_id="corr-dedupe-b")
    second = _decide(doc, view2, preview=preview, prior=prior)
    assert second.intents == ()
    assert second.newly_emitted_operation_keys == ()


def test_short_profile_no_close_rest_unresolved_note(tm: CentralTradingManagerEvaluator) -> None:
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
    out = _decide(doc, view, preview=_preview(primary_side="short"))
    assert out.unresolved_notes == ()


def test_short_primary_blocked_actions_match_legacy_direction_config() -> None:
    from hlm.core.trading_manager.coordinator_direction import (
        short_primary_unsupported_coordinator_action as v2_unsupported,
    )
    from research_charts.hlm_direction_config_v1 import short_primary_unsupported_coordinator_action as legacy_unsupported

    sample = (
        "ENTRY_LIMIT_AMEND",
        "OPENING_HEDGE_CANCEL",
        "DYNAMIC_BE_EXIT_SYNC",
        "INITIAL_LONG_TP_SYNC",
        "HEDGE_OPEN_50",
    )
    for action in sample:
        assert v2_unsupported(action) == legacy_unsupported(action)


def test_short_primary_entry_limit_amend_blocked_at_enforcement_gate(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "1")
    from research_charts.hlm_trade_coordinator_v1 import (
        ACTION_ENTRY_LIMIT_AMEND,
        require_coordinator_write_authorization,
    )

    doc = _session(primary_side="short", open_orders_snapshot_ok=True)
    out = require_coordinator_write_authorization(
        session_doc=doc,
        symbol=_SYM,
        live_setup_id=_LIVE,
        action=ACTION_ENTRY_LIMIT_AMEND,
        preview=_preview(primary_side="short"),
    )
    assert out.get("authorized") is False
    assert out.get("reason") == "SHORT_PRIMARY_UNSUPPORTED_PHASE"


def test_require_authorization_fail_closed_without_mutate_port(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "1")
    from hlm.core.trading_manager import coordinator_runtime_ports as crp_mod
    from hlm.core.trading_manager.coordinator_runtime_ports import COORDINATOR_PORT_MISSING_MUTATE, CoordinatorRuntimePorts
    from hlm.core.trading_manager.coordinator_write_authorization import require_coordinator_write_authorization

    saved = crp_mod._PORTS
    crp_mod._PORTS = CoordinatorRuntimePorts()
    try:
        doc = _session(hlm_main_state=S3_LONG_CONFIRMED, open_orders_snapshot_ok=True)
        preview = _preview()
        out = require_coordinator_write_authorization(
            session_doc=doc,
            symbol=_SYM,
            live_setup_id=_LIVE,
            action=ACTION_HEDGE_OPEN_50,
            accounting_long=Decimal("500"),
            accounting_short=Decimal("0"),
            open_orders=[],
            open_orders_snapshot_ok=True,
            preview=preview,
        )
        assert out.get("authorized") is False
        assert out.get("reason") == COORDINATOR_PORT_MISSING_MUTATE
    finally:
        crp_mod._PORTS = saved
        from research_charts.hlm_trade_coordinator_v1 import _wire_coordinator_runtime_ports

        _wire_coordinator_runtime_ports()


def test_invalid_explicit_primary_side_raises_before_coordinator_allows_entry() -> None:
    doc = _session(primary_side="bogus", open_orders_snapshot_ok=True)
    preview = _preview()
    with pytest.raises(HlmHedgeValidationError):
        evaluate_trade_coordinator(
            session_doc=doc,
            symbol=_SYM,
            live_setup_id=_LIVE,
            accounting_long=Decimal("0"),
            accounting_short=Decimal("0"),
            open_orders=[],
            open_orders_snapshot_ok=True,
            preview=preview,
            source_path="test_invalid_primary_side",
        )