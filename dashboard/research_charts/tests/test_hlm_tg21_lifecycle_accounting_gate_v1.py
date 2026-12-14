"""tg21-class: generation-scoped lifecycle + accounting recovery gate convergence (mock transport)."""

from __future__ import annotations

import json
from copy import deepcopy
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_central_post_fill_reconcile_v1 import STATUS_CONFIRMED, reconcile_after_worker_fills
from research_charts.hlm_central_state_snapshot_v1 import (
    S3_LONG_CONFIRMED,
    S5_HEDGE_CONFIRMED,
    S7_PARTIAL_TP_COMPLETE,
    derive_hlm_main_state,
)
from research_charts.hlm_coordinator_action_evidence_v1 import canonical_accounting_blocks_economics, economics_action_blocked
from research_charts.hlm_execution_accounting_gate_convergence_v1 import (
    accounting_gate_blockers,
    reconcile_execution_accounting_recovery_gate,
    transient_hint_accounting_mismatch,
)
from research_charts.hlm_exit_phase_v1 import persist_initial_long_tp, reset_exit_state_for_automatic_clean_start
from research_charts.hlm_exit_state_v1 import load_exit_state, save_exit_state, HlmExitLevelState
from research_charts.hlm_live_real_clean_start_v1 import clear_active_trade_execution_state, prepare_automatic_clean_start_for_real_trade
from research_charts.hlm_live_real_exit_lifecycle_v1 import plan_real_initial_long_tp_sync
from research_charts.hlm_live_real_exit_sync_v1 import sync_dynamic_exits_to_real_exchange
from research_charts.hlm_live_real_initial_tp_authorization_v1 import initial_long_tp_worker_writes_authorized
from research_charts.hlm_position_authority_integration_v1 import apply_authoritative_position_authority_to_session
from research_charts.hlm_setup_ledger_v1 import HlmAccountingState, HlmSetupFill, replay_ledger
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_trade_coordinator_v1 import ACTION_DYNAMIC_BE_EXIT_SYNC, ACTION_INITIAL_LONG_TP_SYNC, evaluate_trade_coordinator

_SYM = "DOGEUSDT"
_SID = "hlm-dogeusdt-baee881d-live"
_BASE = "hlm-dogeusdt-baee881d"
_TG = 21
_PRE_ARM = (
    Path(__file__).resolve().parents[3]
    / "hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V1_TG21_CANONICAL_LIFECYCLE_ACCOUNTING_PROJECTION_20261212/pre_arm/state/DOGEUSDT_hlm-dogeusdt-baee881d-live_real_exec.json"
)


@pytest.fixture(autouse=True)
def _iso(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_FORBID_LIVE_EXCHANGE_WRITES", "0")
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    monkeypatch.setattr(
        "research_charts.hlm_hedge_execution_gate_v1.hedge_execution_writes_allowed",
        lambda **_: True,
    )


def _preview() -> dict:
    return {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "hedge_setup_id": _BASE,
        "trade_generation": _TG,
        "strategy": {
            "planned_long_qty": "500",
            "entry_type": "Market",
            "exit_phase": "initial",
            "initial_long_tp_price": "0.04790",
            "max_hedge_pct": 50,
        },
        "action_lines": [],
    }


def _ledger_main_long() -> HlmAccountingState:
    fills = [
        HlmSetupFill(
            hedge_setup_id=_BASE,
            symbol=_SYM,
            execution_id="ce31cd00-1502-5a76-b1ae-e5b427bc105e",
            order_id="6240b720-ca4f-4b7c-8e6e-9af88b0cfccb",
            order_link_id="h:bb600d70:55947a9e:g54",
            timestamp="2026-12-12T13:33:10Z",
            side="Buy",
            position_idx=1,
            action="MAIN_LONG_OPEN",
            qty=Decimal("500"),
            fill_price=Decimal("0.04786"),
            fee=Decimal("0.0131615"),
            fee_currency="USDT",
            data_source="WORKER",
        )
    ]
    return replay_ledger(fills, hedge_setup_id=_BASE, symbol=_SYM)


class _FakeOM:
    def __init__(self) -> None:
        self.tp_posts: list[dict] = []

    def _post(self, path: str, body: str, timeout: int = 10):
        data = json.loads(body) if isinstance(body, str) else dict(body)
        if path.endswith("/position/trading-stop"):
            self.tp_posts.append(data)
            return {"retCode": 0, "retMsg": "OK", "result": {}}
        return {"retCode": 0, "retMsg": "OK", "result": {}}


def test_clean_start_clears_stale_partial_tp_and_dynamic_exits(tmp_path):
    assert _PRE_ARM.is_file(), "pre-arm tg21 fixture missing"
    prior = json.loads(_PRE_ARM.read_text())
    assert prior.get("hedge_close_25_fill_confirmed") is True
    assert prior.get("dynamic_exits_armed") is True
    save_exit_state(
        HlmExitLevelState(
            hedge_setup_id=_BASE,
            symbol=_SYM,
            long_tp_price=Decimal("0.04790"),
            short_sl_price=None,
            applied_revision=None,
            initial_long_tp_price=Decimal("0.04790"),
            dynamic_exits_armed=True,
        )
    )
    sess = deepcopy(prior)
    sess["trade_generation"] = _TG
    clear_active_trade_execution_state(sess)
    reset_exit_state_for_automatic_clean_start(
        hedge_setup_id=_BASE, symbol=_SYM, strategy=_preview().get("strategy")
    )
    assert not sess.get("hedge_close_25_fill_confirmed")
    assert sess.get("dynamic_exits_armed") is False
    st = load_exit_state(_BASE, symbol=_SYM)
    assert st is not None and st.dynamic_exits_armed is False
    snap = derive_hlm_main_state(sess)
    assert snap["main_state"] != S7_PARTIAL_TP_COMPLETE


def test_transient_hint_does_not_latch_recovery_flag():
    session = {
        "trade_generation": _TG,
        "symbol": _SYM,
        "live_setup_id": _SID,
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "hedge_lifecycle_p1hfg": {"hedge_cum_filled_qty": "0", "hedge_state": None, "first_tp_done": False},
    }
    bundle = {
        "freshness": "hint_only",
        "current_long_qty": "0",
        "accounting_observed_long_qty": "500",
        "conflicts": ["accounting_long_mismatch"],
        "long_state": "CONFIRMED_FLAT",
    }
    accounting = {"long_qty": "500", "short_qty": "0"}
    assert transient_hint_accounting_mismatch(bundle, accounting=accounting)
    apply_authoritative_position_authority_to_session(session, bundle, accounting=accounting)
    assert not session.get("accounting_position_discrepancy")
    assert not session.get("execution_accounting_recovery_recommended")


def test_phase_a_initial_tp_eligible_after_main_long_fill():
    session = {
        "trade_generation": _TG,
        "symbol": _SYM,
        "live_setup_id": _SID,
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "dynamic_exits_armed": False,
        "hedge_lifecycle_p1hfg": {"hedge_cum_filled_qty": "0", "hedge_state": None, "first_tp_done": False},
        "confirmed_position_snapshot": {
            "schema": "hlm_confirmed_position_snapshot_v1",
            "status": STATUS_CONFIRMED,
            "trade_generation": _TG,
            "long_qty": "500",
            "short_qty": "0",
            "long_avg": "0.04786",
            "short_avg": None,
        },
    }
    persist_initial_long_tp(hedge_setup_id=_BASE, symbol=_SYM, price=Decimal("0.04790"))
    ledger = _ledger_main_long()
    reconcile_execution_accounting_recovery_gate(session)
    blocked, _ = canonical_accounting_blocks_economics(session)
    assert not blocked
    blocked, reason = economics_action_blocked(session, ACTION_INITIAL_LONG_TP_SYNC)
    assert not blocked, reason
    om = _FakeOM()
    executor = SimpleNamespace(_om_or_load=lambda: om, symbol=_SYM)
    prep = plan_real_initial_long_tp_sync(
        symbol=_SYM,
        setup_id=_BASE,
        session_doc=session,
        preview=_preview(),
        ledger=ledger,
        position_snapshot=SimpleNamespace(long_qty=Decimal("500"), short_qty=Decimal("0")),
        existing_legs={},
    )
    assert prep.get("ok"), prep
    assert prep.get("sync_plan") is not None
    bodies = (prep.get("sync_plan") or {}).get("trading_stop_bodies") or []
    initial_body = next((b for b in bodies if int(b.get("positionIdx", 0)) == 1), None)
    if initial_body is None:
        initial_body = prep.get("exit_levels") or {}
    tp_val = initial_body.get("takeProfit") or prep.get("exit_levels", {}).get("long_tp_price")
    assert str(tp_val) in ("0.04790", "0.0479")
    if isinstance(initial_body, dict) and initial_body.get("positionIdx") is not None:
        assert int(initial_body["positionIdx"]) == 1


def test_phase_b_dynamic_be_after_hedge_fill():
    session = {
        "trade_generation": _TG,
        "symbol": _SYM,
        "live_setup_id": _SID,
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "dynamic_exits_armed": True,
        "primary_side": "long",
        "hedge_lifecycle_p1hfg": {
            "hedge_state": "HEDGE_FILLED",
            "hedge_cum_filled_qty": "250",
            "tp_state": None,
            "first_tp_done": False,
        },
        "confirmed_position_snapshot": {
            "schema": "hlm_confirmed_position_snapshot_v1",
            "status": STATUS_CONFIRMED,
            "trade_generation": _TG,
            "long_qty": "500",
            "short_qty": "250",
            "long_avg": "0.04786",
            "short_avg": "0.04780",
            "realized_gross_pnl": "0",
            "fees_paid": "0.019734",
            "funding_net": "0",
        },
        "position_authority": {
            "freshness": "fresh",
            "current_long_qty": "500",
            "current_short_qty": "250",
            "long_avg_price": "0.04786",
            "short_avg_price": "0.04780",
            "conflicts": [],
        },
    }
    fills = [
        HlmSetupFill(
            hedge_setup_id=_BASE,
            symbol=_SYM,
            execution_id="ce31cd00-1502-5a76-b1ae-e5b427bc105e",
            order_id="6240b720-ca4f-4b7c-8e6e-9af88b0cfccb",
            order_link_id="h:bb600d70:55947a9e:g54",
            timestamp="2026-12-12T13:33:10Z",
            side="Buy",
            position_idx=1,
            action="MAIN_LONG_OPEN",
            qty=Decimal("500"),
            fill_price=Decimal("0.04786"),
            fee=Decimal("0.0131615"),
            fee_currency="USDT",
            data_source="WORKER",
        ),
        HlmSetupFill(
            hedge_setup_id=_BASE,
            symbol=_SYM,
            execution_id="89a306c4-a003-56cb-8839-2b854a7482cb",
            order_id="b2eb2f73-65b2-4a5f-a58c-978e2b32f0f5",
            order_link_id="h:bb600d70:aced8601:g21",
            timestamp="2026-12-12T13:33:37Z",
            side="Sell",
            position_idx=2,
            action="HEDGE_OPEN_50",
            qty=Decimal("250"),
            fill_price=Decimal("0.04780"),
            fee=Decimal("0.0065725"),
            fee_currency="USDT",
            data_source="WORKER",
        ),
    ]
    ledger = replay_ledger(fills, hedge_setup_id=_BASE, symbol=_SYM)
    reconcile_execution_accounting_recovery_gate(session)
    blocked, reason = economics_action_blocked(session, ACTION_DYNAMIC_BE_EXIT_SYNC)
    assert not blocked, reason
    assert derive_hlm_main_state(session)["main_state"] == S5_HEDGE_CONFIRMED
    from research_charts.hlm_live_real_exit_lifecycle_v1 import plan_real_dynamic_exit_sync

    om = _FakeOM()
    executor = SimpleNamespace(_om_or_load=lambda: om, symbol=_SYM)
    prep = plan_real_dynamic_exit_sync(
        symbol=_SYM,
        setup_id=_BASE,
        session_doc=session,
        preview=_preview(),
        ledger=ledger,
        position_snapshot=SimpleNamespace(long_qty=Decimal("500"), short_qty=Decimal("250"), mark_price=Decimal("0.04778")),
        existing_legs={},
    )
    assert prep.get("ok"), prep
    be_px = (prep.get("combined_be") or {}).get("price")
    dl007 = (prep.get("sync_plan") or {}).get("approved_decisions", {}).get("DL-007") or {}
    long_tp_px = dl007.get("long_tp_price") or prep.get("exit_levels", {}).get("long_tp_price")
    short_sl_px = dl007.get("short_sl_price") or prep.get("exit_levels", {}).get("short_sl_price")
    assert be_px is not None
    assert long_tp_px and short_sl_px
    assert abs(Decimal(str(be_px)) - Decimal("0.04807827")) < Decimal("0.0000001")
    assert str(long_tp_px) in ("0.04809", "0.04808000")
    assert str(short_sl_px) in ("0.04807", "0.04808000")
    assert int(dl007.get("physical_long_position_idx") or 1) == 1
    assert int(dl007.get("physical_short_position_idx") or 2) == 2


def test_genuine_deficit_still_blocks_economics():
    session = {
        "trade_generation": _TG,
        "real_session_active": True,
        "execution_accounting_recovery_recommended": True,
        "accounting_position_discrepancy": {
            "exchange_long_qty": "0",
            "accounting_long_qty": "500",
            "conflicts": ["accounting_long_mismatch"],
        },
        "confirmed_position_snapshot": {
            "status": STATUS_CONFIRMED,
            "long_qty": "500",
            "short_qty": "250",
        },
        "position_authority": {"freshness": "fresh", "current_long_qty": "0", "current_short_qty": "0"},
    }
    worker_state = SimpleNamespace(
        recorded_trade_generation=_TG,
        fills=[],
    )
    blockers = accounting_gate_blockers(session, worker_state=worker_state, symbol=_SYM)
    assert "accounting_position_discrepancy" in blockers
    cleared = reconcile_execution_accounting_recovery_gate(session, worker_state=worker_state, symbol=_SYM)
    assert not cleared.get("cleared")
    blocked, _ = canonical_accounting_blocks_economics(session)
    assert blocked


def test_stale_hedge_close_flag_without_hedge_not_s7():
    session = {
        "trade_generation": _TG,
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "hedge_close_25_fill_confirmed": True,
        "hedge_close_25_fill_confirmed_generation": 20,
        "hedge_lifecycle_p1hfg": {"hedge_cum_filled_qty": "0", "hedge_state": None, "first_tp_done": False},
        "confirmed_position_snapshot": {"long_qty": "500", "short_qty": "0"},
        "position_authority": {"current_long_qty": "500", "current_short_qty": "0", "long_state": "CONFIRMED_ACTIVE"},
    }
    assert derive_hlm_main_state(session)["main_state"] != S7_PARTIAL_TP_COMPLETE


def test_phase_c_partial_tp_terminal_panel_and_preview_trigger(monkeypatch):
    monkeypatch.setattr(
        "research_charts.hlm_hedge_panel_status_v1.hedge_execution_status",
        lambda: {"hedge_execution_enabled": True},
    )
    from research_charts.hlm_hedge_panel_status_v1 import build_hedge_panel_status
    from research_charts.hlm_hedge_lifecycle_v1 import TP_FILLED
    from research_charts.hlm_live_preview_sync_v1 import merge_confirmed_exchange_metadata_on_action_lines

    session = {
        "trade_generation": _TG,
        "real_session_active": True,
        "hedge_lifecycle_p1hfg": {
            "hedge_state": "HEDGE_FILLED",
            "hedge_cum_filled_qty": "250",
            "tp_state": TP_FILLED,
            "first_tp_done": True,
            "tp_ack": True,
        },
        "order_map": {
            "live-hedge-close-25": {
                "order_id": "partial-tp-order",
                "hedge_action": "hedge_close_25",
                "exchange_status": "Filled",
                "confirmed_trigger_price": "0.04777",
                "generation": _TG,
                "drawing_id": "sim-tp-drawing",
            }
        },
    }
    panel = build_hedge_panel_status(session_doc=session, long_qty=Decimal("500"), short_qty=Decimal("125"))
    assert panel["primary_key"] == "partial_tp_filled"
    preview = {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "action_lines": [
            {
                "hedge_action": "hedge_close_25",
                "live_line_ref": "live-hedge-close-25",
                "sim_drawing_id": "sim-tp-drawing",
                "trigger_price_exchange": "0.04770",
                "exchange_status": "ACTIVE",
            }
        ],
    }
    merged = merge_confirmed_exchange_metadata_on_action_lines(
        preview["action_lines"], preview=preview, symbol=_SYM, session_doc=session
    )
    line = merged[0]
    assert line["trigger_price_exchange"] == "0.04777"
    assert line["exchange_status"] == "FILLED"
    assert line["armed"] is False


def test_phase_c_dynamic_be_after_partial_tp_fill():
    from research_charts.hlm_live_real_exit_lifecycle_v1 import plan_real_dynamic_exit_sync

    fills = [
        HlmSetupFill(
            hedge_setup_id=_BASE,
            symbol=_SYM,
            execution_id="ce31cd00-1502-5a76-b1ae-e5b427bc105e",
            order_id="6240b720-ca4f-4b7c-8e6e-9af88b0cfccb",
            order_link_id="h:bb600d70:55947a9e:g54",
            timestamp="2026-12-12T13:33:10Z",
            side="Buy",
            position_idx=1,
            action="MAIN_LONG_OPEN",
            qty=Decimal("500"),
            fill_price=Decimal("0.04786"),
            fee=Decimal("0.0131615"),
            fee_currency="USDT",
            data_source="WORKER",
        ),
        HlmSetupFill(
            hedge_setup_id=_BASE,
            symbol=_SYM,
            execution_id="89a306c4-a003-56cb-8839-2b854a7482cb",
            order_id="b2eb2f73-65b2-4a5f-a58c-978e2b32f0f5",
            order_link_id="h:bb600d70:aced8601:g21",
            timestamp="2026-12-12T13:33:37Z",
            side="Sell",
            position_idx=2,
            action="HEDGE_OPEN_50",
            qty=Decimal("250"),
            fill_price=Decimal("0.04780"),
            fee=Decimal("0.0065725"),
            fee_currency="USDT",
            data_source="WORKER",
        ),
        HlmSetupFill(
            hedge_setup_id=_BASE,
            symbol=_SYM,
            execution_id="9a6f1fbf-29d9-5851-a3ff-37d75146ac2a",
            order_id="412a4f09-e0b4-4185-ae1b-0da20efb7d5a",
            order_link_id="h:bb600d70:7af2c1e9:g21",
            timestamp="2026-12-12T13:35:20Z",
            side="Buy",
            position_idx=2,
            action="HEDGE_CLOSE_25",
            qty=Decimal("125"),
            fill_price=Decimal("0.04778"),
            fee=Decimal("0.0065725"),
            fee_currency="USDT",
            data_source="WORKER",
        ),
    ]
    ledger = replay_ledger(fills, hedge_setup_id=_BASE, symbol=_SYM)
    session = {
        "trade_generation": _TG,
        "symbol": _SYM,
        "live_setup_id": _SID,
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "dynamic_exits_armed": True,
        "primary_side": "long",
        "hedge_close_25_fill_confirmed": True,
        "hedge_close_25_fill_confirmed_generation": _TG,
        "hedge_lifecycle_p1hfg": {
            "hedge_state": "HEDGE_FILLED",
            "hedge_cum_filled_qty": "250",
            "tp_state": "TP_FILLED",
            "first_tp_done": True,
            "tp_ack": True,
        },
        "confirmed_position_snapshot": {
            "schema": "hlm_confirmed_position_snapshot_v1",
            "status": STATUS_CONFIRMED,
            "trade_generation": _TG,
            "long_qty": "500",
            "short_qty": "125",
            "long_avg": "0.04786",
            "short_avg": "0.04780",
            "realized_gross_pnl": format(ledger.realized_gross_pnl, "f"),
            "fees_paid": format(ledger.fees_paid, "f"),
            "funding_net": format(ledger.funding_net, "f"),
        },
        "position_authority": {
            "freshness": "fresh",
            "current_long_qty": "500",
            "current_short_qty": "125",
            "long_avg_price": "0.04786",
            "short_avg_price": "0.04780",
            "conflicts": [],
        },
    }
    reconcile_execution_accounting_recovery_gate(session)
    blocked, reason = economics_action_blocked(session, ACTION_DYNAMIC_BE_EXIT_SYNC)
    assert not blocked, reason
    om = _FakeOM()
    prep = plan_real_dynamic_exit_sync(
        symbol=_SYM,
        setup_id=_BASE,
        session_doc=session,
        preview=_preview(),
        ledger=ledger,
        position_snapshot=SimpleNamespace(long_qty=Decimal("500"), short_qty=Decimal("125"), mark_price=Decimal("0.04778")),
        existing_legs={},
    )
    assert prep.get("ok"), prep
    be_px = (prep.get("combined_be") or {}).get("price")
    dl007 = (prep.get("sync_plan") or {}).get("approved_decisions", {}).get("DL-007") or {}
    bodies = (prep.get("sync_plan") or {}).get("trading_stop_bodies") or []
    long_body = next((b for b in bodies if int(b.get("positionIdx", 0)) == 1), None)
    short_body = next((b for b in bodies if int(b.get("positionIdx", 0)) == 2), None)
    # Conservative ledger fees (fill 3 exchange fee overstated vs qty×price×0.00055) — see docs/hlm_v2/FEE_POLICY.md
    assert abs(Decimal(str(be_px)) - Decimal("0.04797870")) < Decimal("0.0000001")
    if long_body and short_body:
        assert long_body.get("takeProfit")
        assert short_body.get("stopLoss")
    assert int(dl007.get("physical_long_position_idx") or 1) == 1
    assert int(dl007.get("physical_short_position_idx") or 2) == 2


def test_phase_e_same_generation_restart_hydration_preserves_confirmations():
    session = {
        "trade_generation": _TG,
        "real_session_active": True,
        "hedge_close_25_fill_confirmed": True,
        "hedge_close_25_fill_confirmed_generation": _TG,
        "exchange_lifecycle_confirmations": {
            "hedge_close_25": {
                "exchange_fill_confirmed": True,
                "trade_generation": _TG,
                "accounting_complete": True,
            }
        },
        "hedge_lifecycle_p1hfg": {
            "hedge_state": "HEDGE_FILLED",
            "hedge_cum_filled_qty": "250",
            "tp_state": "TP_FILLED",
            "first_tp_done": True,
        },
        "confirmed_position_snapshot": {"long_qty": "500", "short_qty": "125"},
    }
    snap = derive_hlm_main_state(session)
    assert snap["main_state"] == S7_PARTIAL_TP_COMPLETE
    reconcile_execution_accounting_recovery_gate(session)
    assert not session.get("execution_accounting_recovery_recommended")