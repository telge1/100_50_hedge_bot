"""TG44 — partial-TP amend confirm vs terminal fill race (productive confirm path)."""

from __future__ import annotations

import json
import os
import sys
import time
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))
sys.path.insert(0, str(DASHBOARD_ROOT.parent / "src"))

from fixed_cycle_hedge_bot.order_manager import BybitOrderManager
from hlm.execution.order_confirm.hedge_trigger_amend import confirm_hedge_conditional_trigger_amend

from research_charts.hlm_live_partial_tp_amend_fill_evidence_v1 import (
    partial_tp_amend_confirm_terminal_fill_evidence,
)
from research_charts.hlm_setup_actions_v1 import HEDGE_CLOSE_25
from research_charts.hlm_setup_ledger_v1 import HlmSetupFill
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

_OID = "75155d36-f259-441f-a70b-3e1ba7b41589"
_OLD_TRIG = "0.04788"
_NEW_TRIG = "0.04790"


@pytest.fixture(autouse=True)
def _iso(tmp_path, monkeypatch):
    from research_charts.hlm_execution_runtime_shim_v1 import _wire_execution_runtime_ports

    _wire_execution_runtime_ports()
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    for key in ("HLM_FORBID_LIVE_EXCHANGE_WRITES", "HLM_AUDIT_READ_ONLY", "HLM_DIAGNOSTIC_READ_ONLY"):
        monkeypatch.delenv(key, raising=False)
    if os.environ.get("PYTEST_CURRENT_TEST") and os.environ.get("HLM_TEST_ISOLATION_ACTIVE") == "1":
        monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")


def _session_doc(*, partial_tp_qty: str = "125") -> dict:
    return {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-dogeusdt-baee881d-live",
        "trade_generation": 44,
        "hedge_lifecycle_p1hfg": {
            "tp_ack": True,
            "tp_state": "TP_ACTIVE",
            "tp_submitted_qty": partial_tp_qty,
            "tp_order_id": _OID,
        },
        "order_map": {
            "ll-tp": {
                "order_id": _OID,
                "hedge_action": "hedge_close_25",
                "partial_tp_qty": partial_tp_qty,
                "confirmed_trigger_price": _OLD_TRIG,
            }
        },
    }


def _close25_fill(*, exec_id: str, qty: str) -> HlmSetupFill:
    return HlmSetupFill(
        hedge_setup_id="hlm-dogeusdt-baee881d",
        symbol="DOGEUSDT",
        execution_id=exec_id,
        order_id=_OID,
        order_link_id="ll-tp",
        timestamp="1",
        side="Buy",
        position_idx=2,
        action=HEDGE_CLOSE_25,
        qty=Decimal(qty),
        fill_price=Decimal("0.04788"),
        fee=Decimal("0"),
        fee_currency="USDT",
        data_source="WORKER",
    )


class _FilledAfterAmendOM(BybitOrderManager):
    def __init__(self, *, filled: bool = True) -> None:
        super().__init__("", "")
        self._filled = filled
        self.amended = False
        self.amend_calls: list[dict] = []

    def fetch_open_orders(self, symbol, category="linear"):
        if self._filled and self.amended:
            return [
                {
                    "orderId": _OID,
                    "orderStatus": "Filled",
                    "triggerPrice": _OLD_TRIG,
                }
            ]
        return [
            {
                "orderId": _OID,
                "orderStatus": "Untriggered",
                "triggerPrice": _OLD_TRIG,
            }
        ]

    def _post(self, path: str, body: str, timeout: int = 10):
        if path == "/v5/order/amend":
            self.amended = True
            self.amend_calls.append(json.loads(body))
            return {"retCode": 0, "retMsg": "OK", "result": {"orderId": _OID}}
        return {"retCode": 0, "retMsg": "OK", "result": {}}


def test_baseline_confirm_filled_without_evidence_is_confirm_failure():
    """RED class: filled order during amend window without fill evidence stays a confirm error."""
    om = _FilledAfterAmendOM()
    om.amended = True
    out = confirm_hedge_conditional_trigger_amend(
        om,
        symbol="DOGEUSDT",
        order_id=_OID,
        expected_trigger=_NEW_TRIG,
        timeout=0.2,
        poll_sec=0.02,
        terminal_fill_evidence=None,
    )
    assert out.get("confirmed") is False
    assert out.get("reason") == "order_no_longer_untriggered"


def test_full_fill_evidence_supersedes_amend_confirm():
    doc = _session_doc()
    fills = [_close25_fill(exec_id="tg44-amend-race-exec", qty="125")]

    def _evidence():
        return partial_tp_amend_confirm_terminal_fill_evidence(doc, order_id=_OID, fill_rows=fills)

    om = _FilledAfterAmendOM()
    om.amended = True
    out = confirm_hedge_conditional_trigger_amend(
        om,
        symbol="DOGEUSDT",
        order_id=_OID,
        expected_trigger=_NEW_TRIG,
        timeout=0.2,
        poll_sec=0.02,
        terminal_fill_evidence=_evidence,
    )
    assert out.get("amend_superseded_by_terminal_fill") is True
    assert out.get("ok") is True
    assert "trigger_price_exchange" not in out or out.get("trigger_price_exchange") != _NEW_TRIG


def test_partial_fill_during_amend_does_not_supersede_confirm():
    doc = _session_doc(partial_tp_qty="125")
    fills = [_close25_fill(exec_id="partial-only", qty="40")]

    def _evidence():
        return partial_tp_amend_confirm_terminal_fill_evidence(doc, order_id=_OID, fill_rows=fills)

    om = _FilledAfterAmendOM()
    om.amended = True
    out = confirm_hedge_conditional_trigger_amend(
        om,
        symbol="DOGEUSDT",
        order_id=_OID,
        expected_trigger=_NEW_TRIG,
        timeout=0.2,
        poll_sec=0.02,
        terminal_fill_evidence=_evidence,
    )
    assert out.get("amend_superseded_by_terminal_fill") is not True
    assert out.get("confirmed") is False


def test_confirm_timeout_without_fill_remains_failure():
    class _VanishOM(BybitOrderManager):
        def fetch_open_orders(self, symbol, category="linear"):
            return []

        def _post(self, path: str, body: str, timeout: int = 10):
            return {"retCode": 0, "retMsg": "OK", "result": {}}

    out = confirm_hedge_conditional_trigger_amend(
        _VanishOM("", ""),
        symbol="DOGEUSDT",
        order_id=_OID,
        expected_trigger=_NEW_TRIG,
        timeout=0.15,
        poll_sec=0.05,
        terminal_fill_evidence=lambda: None,
    )
    assert out.get("confirmed") is False
    assert out.get("reason") == "trigger_price_confirm_timeout"


def test_deactivated_without_execution_not_treated_as_fill():
    class _DeactivatedOM(BybitOrderManager):
        def fetch_open_orders(self, symbol, category="linear"):
            return [{"orderId": _OID, "orderStatus": "Deactivated", "triggerPrice": _OLD_TRIG}]

    doc = _session_doc()
    out = confirm_hedge_conditional_trigger_amend(
        _DeactivatedOM("", ""),
        symbol="DOGEUSDT",
        order_id=_OID,
        expected_trigger=_NEW_TRIG,
        timeout=0.2,
        poll_sec=0.02,
        terminal_fill_evidence=lambda: partial_tp_amend_confirm_terminal_fill_evidence(
            doc, order_id=_OID, fill_rows=[]
        ),
    )
    assert out.get("amend_superseded_by_terminal_fill") is not True
    assert out.get("confirmed") is False


def test_successful_amend_confirm_unchanged():
    class _AmendOkOM(BybitOrderManager):
        def fetch_open_orders(self, symbol, category="linear"):
            return [{"orderId": _OID, "orderStatus": "Untriggered", "triggerPrice": _NEW_TRIG}]

    out = confirm_hedge_conditional_trigger_amend(
        _AmendOkOM("", ""),
        symbol="DOGEUSDT",
        order_id=_OID,
        expected_trigger=_NEW_TRIG,
        timeout=0.3,
        poll_sec=0.05,
    )
    assert out.get("confirmed") is True
    assert Decimal(str(out.get("trigger_price_exchange"))) == Decimal(_NEW_TRIG)


def test_repeated_terminal_lifecycle_apply_is_idempotent():
    from research_charts.hlm_hedge_lifecycle_v1 import TP_FILLED
    from research_charts.hlm_order_exchange_lifecycle_integration_v1 import (
        apply_worker_applied_fill_exchange_lifecycle,
    )

    doc = _session_doc()
    fills = [_close25_fill(exec_id="dup-evidence-exec", qty="125")]
    pairs = [("dup-evidence-exec", _OID)]
    apply_worker_applied_fill_exchange_lifecycle(
        doc, fills=fills, applied_execution_ids=["dup-evidence-exec"], applied_fill_orders=pairs
    )
    apply_worker_applied_fill_exchange_lifecycle(
        doc, fills=fills, applied_execution_ids=["dup-evidence-exec"], applied_fill_orders=pairs
    )
    assert doc.get("hedge_close_25_fill_confirmed") is True
    assert (doc.get("hedge_lifecycle_p1hfg") or {}).get("tp_state") == TP_FILLED


def test_native_partial_tp_amend_full_fill_during_confirm_retires_without_rollback(monkeypatch, tmp_path):
    monkeypatch.setenv("HLM_PARTIAL_TP_NATIVE_AMEND", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_EXEC_DATA_DIR", str(tmp_path / "exec"))
    monkeypatch.setenv("HLM_LIVE_PREVIEW_DATA_DIR", str(tmp_path / "preview"))
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")

    from hlm.execution.real_executor import HlmLiveRealExecutor
    from research_charts.hlm_live_partial_tp_native_amend_v1 import execute_partial_tp_native_trigger_amend
    from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session
    from research_charts.hlm_hedge_lifecycle_v1 import TP_FILLED

    sym = "DOGEUSDT"
    sid = "hlm-dogeusdt-baee881d-live"
    (tmp_path / "exec").mkdir(parents=True, exist_ok=True)
    doc = _session_doc()
    doc["real_session_active"] = True
    doc["entry_order_link_generation"] = 44
    save_real_session(doc, root=tmp_path / "exec")

    fill = _close25_fill(exec_id="tg44-integration-fill", qty="125")
    worker_st = SimpleNamespace(fills=[fill])
    worker_eng = SimpleNamespace(state=worker_st)
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1.get_engine",
        lambda _s: worker_eng,
    )

    from research_charts.hlm_live_price_snapshot_v1 import LivePriceSnapshot

    monkeypatch.setattr(
        "research_charts.hlm_live_price_snapshot_v1.fetch_live_price_snapshot",
        lambda _s: LivePriceSnapshot(
            symbol=sym,
            last_price=Decimal("0.04000"),
            mark_price=None,
            source="test",
            fetched_at=time.time(),
        ),
    )

    om = _FilledAfterAmendOM()
    ex = HlmLiveRealExecutor(order_manager=om)
    sess = MagicMock()
    sess.symbol = sym
    sess.live_setup_id = sid
    sess.exec_root = tmp_path / "exec"
    sess.executor = ex

    out = execute_partial_tp_native_trigger_amend(
        sess,
        live_line_ref="ll-tp",
        line={"trigger_direction": "up", "trigger_price_exchange": _OLD_TRIG},
        new_trigger=_NEW_TRIG,
        mapped_order_id=_OID,
    )
    assert out.get("ok") is True
    assert out.get("terminal_fill_during_amend_confirm") is True
    assert out.get("chart_rollback") is not True
    assert len(om.amend_calls) == 1

    persisted = load_real_session(sym, sid, root=tmp_path / "exec") or {}
    assert persisted.get("hedge_close_25_fill_confirmed") is True
    assert (persisted.get("hedge_lifecycle_p1hfg") or {}).get("tp_state") == TP_FILLED
    assert (persisted["order_map"]["ll-tp"].get("confirmed_trigger_price") or _OLD_TRIG) == _OLD_TRIG