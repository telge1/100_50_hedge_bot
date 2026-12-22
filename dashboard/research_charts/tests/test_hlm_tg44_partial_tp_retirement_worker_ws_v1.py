"""TG44 — partial TP retirement via worker WS ledger apply + exchange lifecycle writers."""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))

from research_charts.hlm_central_state_snapshot_v1 import apply_central_state_snapshot_dual_write
from hlm.core.state_machine.snapshot_derive import partial_tp_fill_confirmed

from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_FILLED, HEDGE_PARTIALLY_FILLED, TP_FILLED
from research_charts.hlm_live_partial_tp_overlay_v1 import build_real_partial_tp_overlay
from research_charts.hlm_live_terminal_order_chart_v1 import (
    partial_tp_drawing_retired,
    partial_tp_order_display_active,
)
from research_charts.hlm_order_exchange_lifecycle_integration_v1 import (
    apply_worker_applied_fill_exchange_lifecycle,
    hedge_close_25_full_fill_proven,
    ledger_cum_exec_qty_for_order,
    mark_hedge_close_25_execution_accounting_complete,
)
from research_charts.hlm_setup_actions_v1 import HEDGE_CLOSE_25, HEDGE_OPEN_50
from research_charts.hlm_setup_ledger_v1 import HlmSetupFill
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation


@pytest.fixture(autouse=True)
def _iso(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)


_EXEC = "tg44-partial-exec-1"
_EXEC_P1 = "tg44-partial-exec-p1"
_EXEC_P2 = "tg44-partial-exec-p2"
_HEDGE_EXEC = "tg44-hedge-open-exec"
_HEDGE_PARTIAL_EXEC = "tg44-hedge-open-partial-exec"
_OID_TP = "75155d36-f259-441f-a70b-3e1ba7b41589"
_OID_HEDGE = "13b379a2-2312-4c1a-bbfd-1ec96188c3c4"
_TP_REF = "ll-a2030afcf51e"


def _hedge_filled_session(*, tp_state: str = "TP_ACTIVE", partial_tp_qty: str = "125") -> dict:
    return {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-dogeusdt-baee881d-live",
        "trade_generation": 44,
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "hedge_lifecycle_p1hfg": {
            "hedge_state": HEDGE_FILLED,
            "hedge_cum_filled_qty": "250",
            "tp_state": tp_state,
            "tp_order_id": _OID_TP,
            "tp_ack": True,
            "tp_submitted_qty": partial_tp_qty,
            "first_tp_done": False,
        },
        "order_map": {
            _TP_REF: {
                "order_id": _OID_TP,
                "hedge_action": "hedge_close_25",
                "partial_tp_qty": partial_tp_qty,
                "confirmed_trigger_price": "0.04788",
            },
            "ll-hedge": {
                "order_id": _OID_HEDGE,
                "hedge_action": "hedge_open_50",
                "confirmed_trigger_price": "0.04796",
            },
        },
    }


def _preview() -> dict:
    return {
        "action_lines": [
            {
                "live_line_ref": _TP_REF,
                "hedge_action": "hedge_close_25",
                "sim_drawing_id": "sim-tp",
                "trigger_price_exchange": "0.04788",
            }
        ]
    }


def _close25_fill(*, exec_id: str, qty: str) -> HlmSetupFill:
    return HlmSetupFill(
        hedge_setup_id="hlm-dogeusdt-baee881d",
        symbol="DOGEUSDT",
        execution_id=exec_id,
        order_id=_OID_TP,
        order_link_id=None,
        timestamp="1797938163765",
        side="Buy",
        position_idx=2,
        action=HEDGE_CLOSE_25,
        qty=Decimal(qty),
        fill_price=Decimal("0.04799"),
        fee=Decimal("0"),
        fee_currency="USDT",
        data_source="WORKER_WS",
    )


def test_missing_ws_lifecycle_writer_leaves_partial_tp_display_active():
    """Defect replay: ledger/accounting flags without WS lifecycle leave TP line ACTIVE."""
    sess = _hedge_filled_session(tp_state="TP_ACTIVE")
    sess["hedge_close_25_fill_confirmed"] = True
    sess["hedge_close_25_fill_confirmed_generation"] = 44
    mark_hedge_close_25_execution_accounting_complete(sess)
    assert (sess.get("exchange_lifecycle_confirmations") or {}).get("hedge_close_25") is None
    assert partial_tp_order_display_active(sess) is True
    assert build_real_partial_tp_overlay(
        symbol="DOGEUSDT", setup_id=sess["live_setup_id"], session=sess, preview=_preview()
    ) is not None


def test_worker_apply_full_partial_tp_sets_exchange_lifecycle_and_retires_display():
    sess = _hedge_filled_session()
    fills = [_close25_fill(exec_id=_EXEC, qty="125")]
    apply_worker_applied_fill_exchange_lifecycle(
        sess, fills=fills, applied_execution_ids=[_EXEC]
    )
    assert sess["hedge_close_25_fill_confirmed"] is True
    elc = sess["exchange_lifecycle_confirmations"]["hedge_close_25"]
    assert elc["exchange_fill_confirmed"] is True
    assert elc["accounting_complete"] is True
    assert sess["hedge_lifecycle_p1hfg"]["tp_state"] == TP_FILLED
    apply_central_state_snapshot_dual_write(sess)
    subs = sess["hlm_order_substates"]["partial_tp"]
    assert subs["fill_confirmed"] is True
    assert not partial_tp_order_display_active(sess)
    preview = _preview()
    assert build_real_partial_tp_overlay(
        symbol="DOGEUSDT", setup_id=sess["live_setup_id"], session=sess, preview=preview
    ) is None
    meta = {"hedge_action": "hedge_close_25", "owner": "HLM_SIM"}
    assert partial_tp_drawing_retired(sess, meta=meta, preview=preview)


def test_p1hfg_close_25_gate_blocks_premature_full_fill_at_40_of_100():
    sess = _hedge_filled_session(partial_tp_qty="100", tp_state="TP_ACTIVE")
    fills = [_close25_fill(exec_id=_EXEC_P1, qty="40")]
    assert hedge_close_25_full_fill_proven(sess, fills) is False
    apply_worker_applied_fill_exchange_lifecycle(sess, fills=fills, applied_execution_ids=[_EXEC_P1])
    assert sess.get("hedge_close_25_fill_confirmed") is not True
    assert not partial_tp_fill_confirmed(
        session_doc=sess, lifecycle=sess["hedge_lifecycle_p1hfg"]
    )
    assert partial_tp_order_display_active(sess) is True
    if hedge_close_25_full_fill_proven(sess, fills):
        sess["hedge_close_25_fill_confirmed"] = True
    assert sess.get("hedge_close_25_fill_confirmed") is not True


def test_partial_fills_remain_visible_until_target_reached():
    sess = _hedge_filled_session(partial_tp_qty="100")
    fills = [_close25_fill(exec_id=_EXEC_P1, qty="40")]
    apply_worker_applied_fill_exchange_lifecycle(sess, fills=fills, applied_execution_ids=[_EXEC_P1])
    assert sess["hedge_lifecycle_p1hfg"]["tp_state"] == "TP_PARTIALLY_FILLED"
    assert sess.get("hedge_close_25_fill_confirmed") is not True
    assert partial_tp_order_display_active(sess) is True
    fills.append(_close25_fill(exec_id=_EXEC_P2, qty="60"))
    apply_worker_applied_fill_exchange_lifecycle(
        sess, fills=fills, applied_execution_ids=[_EXEC_P2]
    )
    cum = ledger_cum_exec_qty_for_order(fills, order_id=_OID_TP, action=HEDGE_CLOSE_25)
    assert cum == Decimal("100")
    assert sess["hedge_close_25_fill_confirmed"] is True
    assert not partial_tp_order_display_active(sess)


def test_duplicate_applied_exec_does_not_double_lifecycle():
    sess = _hedge_filled_session()
    fills = [_close25_fill(exec_id=_EXEC, qty="125")]
    apply_worker_applied_fill_exchange_lifecycle(
        sess, fills=fills, applied_execution_ids=[_EXEC]
    )
    first_tp = dict(sess["hedge_lifecycle_p1hfg"])
    apply_worker_applied_fill_exchange_lifecycle(
        sess, fills=fills, applied_execution_ids=[_EXEC]
    )
    assert sess["hedge_lifecycle_p1hfg"] == first_tp


def test_hedge_open_fill_records_exchange_lifecycle():
    sess = _hedge_filled_session()
    sess["hedge_lifecycle_p1hfg"]["hedge_target_qty"] = "250"
    fill = HlmSetupFill(
        hedge_setup_id="hlm-dogeusdt-baee881d",
        symbol="DOGEUSDT",
        execution_id=_HEDGE_EXEC,
        order_id=_OID_HEDGE,
        order_link_id="h:bb600d70:f21f3c1e:g44",
        timestamp="1797938037908",
        side="Sell",
        position_idx=2,
        action=HEDGE_OPEN_50,
        qty=Decimal("250"),
        fill_price=Decimal("0.04796"),
        fee=Decimal("0"),
        fee_currency="USDT",
        data_source="WORKER_WS",
    )
    apply_worker_applied_fill_exchange_lifecycle(
        sess, fills=[fill], applied_execution_ids=[_HEDGE_EXEC]
    )
    elc = sess["exchange_lifecycle_confirmations"]["hedge_open_50"]
    assert elc["exchange_fill_confirmed"] is True
    assert elc["accounting_complete"] is True
    assert "execution_accounting_pending" not in sess


def test_lifecycle_writer_failure_surfaces_pending_accounting(monkeypatch):
    sess = _hedge_filled_session()
    fills = [_close25_fill(exec_id=_EXEC, qty="125")]

    import research_charts.hlm_order_exchange_lifecycle_integration_v1 as mod

    real_record = mod.record_execution_ws_fill_exchange_confirmation
    calls = {"n": 0}

    def _flaky(*a, **k):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("lifecycle_writer_fault_injected")
        return real_record(*a, **k)

    monkeypatch.setattr(mod, "record_execution_ws_fill_exchange_confirmation", _flaky)
    out1 = apply_worker_applied_fill_exchange_lifecycle(
        sess, fills=fills, applied_execution_ids=[_EXEC]
    )
    assert out1 and out1[0].get("ok") is False
    assert sess.get("hedge_close_25_fill_confirmed") is not True
    assert sess["execution_accounting_pending"]["hedge_close_25"] is True
    assert sess.get("execution_accounting_recovery_recommended") is True
    apply_worker_applied_fill_exchange_lifecycle(sess, fills=fills, applied_execution_ids=[])
    assert sess["hedge_close_25_fill_confirmed"] is True
    assert sess["hedge_lifecycle_p1hfg"]["tp_state"] == TP_FILLED
    assert not (sess.get("execution_accounting_pending") or {}).get("hedge_close_25")


def test_hedge_open_partial_fill_records_partially_filled_lifecycle():
    sess = _hedge_filled_session()
    sess["hedge_lifecycle_p1hfg"]["hedge_state"] = "HEDGE_PENDING_TRIGGER"
    sess["hedge_lifecycle_p1hfg"]["hedge_target_qty"] = "250"
    sess["hedge_lifecycle_p1hfg"]["hedge_cum_filled_qty"] = "0"
    fill = HlmSetupFill(
        hedge_setup_id="hlm-dogeusdt-baee881d",
        symbol="DOGEUSDT",
        execution_id=_HEDGE_PARTIAL_EXEC,
        order_id=_OID_HEDGE,
        order_link_id="h:bb600d70:f21f3c1e:g44",
        timestamp="1797938037908",
        side="Sell",
        position_idx=2,
        action=HEDGE_OPEN_50,
        qty=Decimal("100"),
        fill_price=Decimal("0.04796"),
        fee=Decimal("0"),
        fee_currency="USDT",
        data_source="WORKER_WS",
    )
    apply_worker_applied_fill_exchange_lifecycle(
        sess, fills=[fill], applied_execution_ids=[_HEDGE_PARTIAL_EXEC]
    )
    assert sess["hedge_lifecycle_p1hfg"]["hedge_state"] == HEDGE_PARTIALLY_FILLED
    elc = sess["exchange_lifecycle_confirmations"]["hedge_open_50"]
    assert elc["exchange_fill_confirmed"] is False
    assert elc["order_status"] == "PartiallyFilled"


def test_partial_tp_unknown_target_does_not_full_fill_or_retire():
    sess = _hedge_filled_session(partial_tp_qty="125", tp_state="TP_ACTIVE")
    del sess["order_map"][_TP_REF]["partial_tp_qty"]
    sess["hedge_lifecycle_p1hfg"].pop("tp_submitted_qty", None)
    fills = [_close25_fill(exec_id=_EXEC, qty="125")]
    apply_worker_applied_fill_exchange_lifecycle(sess, fills=fills, applied_execution_ids=[_EXEC])
    assert sess.get("hedge_close_25_fill_confirmed") is not True
    assert sess["hedge_lifecycle_p1hfg"]["tp_state"] == "TP_PARTIALLY_FILLED"
    assert partial_tp_order_display_active(sess) is True
    elc = sess["exchange_lifecycle_confirmations"]["hedge_close_25"]
    assert elc["order_status"] == "PartiallyFilled"
    assert elc["exchange_fill_confirmed"] is False


def test_partial_tp_invalid_zero_target_does_not_confirm_full_fill():
    sess = _hedge_filled_session(partial_tp_qty="0", tp_state="TP_ACTIVE")
    fills = [_close25_fill(exec_id=_EXEC, qty="125")]
    apply_worker_applied_fill_exchange_lifecycle(sess, fills=fills, applied_execution_ids=[_EXEC])
    assert sess.get("hedge_close_25_fill_confirmed") is not True
    assert sess["hedge_lifecycle_p1hfg"]["tp_state"] != TP_FILLED


def test_partial_tp_target_later_known_full_fill_retires():
    sess = _hedge_filled_session(partial_tp_qty="125", tp_state="TP_ACTIVE")
    del sess["order_map"][_TP_REF]["partial_tp_qty"]
    sess["hedge_lifecycle_p1hfg"].pop("tp_submitted_qty", None)
    fills = [_close25_fill(exec_id=_EXEC, qty="125")]
    apply_worker_applied_fill_exchange_lifecycle(sess, fills=fills, applied_execution_ids=[_EXEC])
    assert sess.get("hedge_close_25_fill_confirmed") is not True
    sess["order_map"][_TP_REF]["partial_tp_qty"] = "125"
    sess["hedge_lifecycle_p1hfg"]["tp_submitted_qty"] = "125"
    apply_worker_applied_fill_exchange_lifecycle(sess, fills=fills, applied_execution_ids=[_EXEC])
    assert sess["hedge_close_25_fill_confirmed"] is True
    assert not partial_tp_order_display_active(sess)


def test_hedge_open_unknown_target_does_not_set_hedge_filled():
    sess = _hedge_filled_session()
    sess["hedge_lifecycle_p1hfg"]["hedge_state"] = "HEDGE_PENDING_TRIGGER"
    sess["hedge_lifecycle_p1hfg"].pop("hedge_target_qty", None)
    fill = HlmSetupFill(
        hedge_setup_id="hlm-dogeusdt-baee881d",
        symbol="DOGEUSDT",
        execution_id=_HEDGE_EXEC,
        order_id=_OID_HEDGE,
        order_link_id="h:bb600d70:f21f3c1e:g44",
        timestamp="1797938037908",
        side="Sell",
        position_idx=2,
        action=HEDGE_OPEN_50,
        qty=Decimal("250"),
        fill_price=Decimal("0.04796"),
        fee=Decimal("0"),
        fee_currency="USDT",
        data_source="WORKER_WS",
    )
    apply_worker_applied_fill_exchange_lifecycle(
        sess, fills=[fill], applied_execution_ids=[_HEDGE_EXEC]
    )
    assert sess["hedge_lifecycle_p1hfg"]["hedge_state"] == HEDGE_PARTIALLY_FILLED
    assert sess["hedge_lifecycle_p1hfg"]["hedge_state"] != HEDGE_FILLED
    elc = sess["exchange_lifecycle_confirmations"]["hedge_open_50"]
    assert elc["exchange_fill_confirmed"] is False