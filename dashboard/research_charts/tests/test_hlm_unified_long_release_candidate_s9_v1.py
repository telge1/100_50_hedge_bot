"""S9 exit reconciliation — canonical LONG path (coordinator enforcement on)."""

from __future__ import annotations

import json
import sys
from decimal import Decimal
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))
sys.path.insert(0, str(DASHBOARD_ROOT.parent / "dashboard" / "research_charts" / "scripts"))

from research_charts.hlm_central_state_snapshot_v1 import S9_EXIT_RECONCILIATION, derive_hlm_main_state
from research_charts.hlm_execution_trace_v1 import bind_trace_context, flush_execution_trace_for_tests
from research_charts.hlm_flat_accounting_recovery_v1 import FLAT_ACCOUNTING_RECOVERY_PENDING_STATUS
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_real_store_v1 import save_real_session
from research_charts.hlm_order_ownership_v1 import setup_order_link_id
from research_charts.hlm_position_authority_v1 import clear_position_authority_store, ingest_rest_reconcile
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_trade_coordinator_v1 import evaluate_trade_coordinator, trade_coordinator_enforcement_enabled

_SYM = "DOGEUSDT"
_BASE = "hlm-dogeusdt-rc-s9"
_SID = f"{_BASE}-live"
_GEN = 18


@pytest.fixture
def s9_env(tmp_path, monkeypatch):
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path / "s9")
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "1")
    monkeypatch.setenv("HLM_EXECUTION_TRACE_MODE", "FULL")
    monkeypatch.setenv("HLM_EXECUTION_TRACE_DIR", str(tmp_path / "trace"))
    assert trade_coordinator_enforcement_enabled() is True
    from research_charts import hlm_setup_registry_v1 as reg_mod

    reg_mod._save({_SYM: _BASE})
    clear_position_authority_store()
    yield iso
    clear_position_authority_store()
    flush_execution_trace_for_tests()


def test_s9_long_flat_short_hedge_exit_reconciliation_canonical(s9_env):
    bind_trace_context(symbol=_SYM, live_setup_id=_SID, trade_generation=_GEN)
    hedge_link = setup_order_link_id(_BASE, "hedge-open-50", generation=_GEN)
    entry_link = setup_order_link_id(_BASE, "live-entry", generation=_GEN)
    sess = {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "trade_generation": _GEN,
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "primary_side": "long",
        "order_map": {
            LIVE_ENTRY_REF: {"order_id": "entry-rc-s9", "order_link_id": entry_link},
            "ll-hedge-1": {
                "order_id": "hedge-rc-s9",
                "order_link_id": hedge_link,
                "hedge_action": "hedge_open_50",
            },
        },
        "hedge_lifecycle_p1hfg": {
            "hedge_state": "HEDGE_FILLED",
            "hedge_cum_filled_qty": "250",
            "hedge_target_qty": "250",
            "first_tp_done": True,
            "tp_state": None,
        },
        "confirmed_position_snapshot": {
            "status": "confirmed",
            "symbol": _SYM,
            "live_setup_id": _SID,
            "trade_generation": _GEN,
            "long_qty": "0",
            "short_qty": "250",
            "long_avg": None,
            "short_avg": "0.046",
        },
        "accounting": {"long_qty": "0", "short_qty": "250"},
    }
    save_real_session(sess, root=s9_env["real_exec"])
    ingest_rest_reconcile(
        symbol=_SYM,
        live_setup_id=_SID,
        trade_generation=_GEN,
        reconcile={
            "ok": True,
            "positions": {
                "long": [{"size": "0", "positionIdx": 1}],
                "short": [{"size": "250", "avgPrice": "0.046", "positionIdx": 2}],
            },
            "positions_read": {"ok": True},
        },
    )
    derived = derive_hlm_main_state(sess)
    assert derived["main_state"] == S9_EXIT_RECONCILIATION, derived
    assert "long_flat_short_open_not_s10" in (derived.get("reasons") or []) or "exit_reconciliation_active" in (
        derived.get("reasons") or []
    )
    coord = evaluate_trade_coordinator(
        session_doc=sess,
        symbol=_SYM,
        live_setup_id=_SID,
        accounting_long=Decimal("0"),
        accounting_short=Decimal("250"),
        open_orders_snapshot_ok=True,
    )
    assert coord.get("main_state") == S9_EXIT_RECONCILIATION, coord
    allowed = {a.get("action") for a in coord.get("allowed_actions") or []}
    assert "MAIN_LONG_OPEN" not in allowed
    assert "HEDGE_OPEN_50" not in allowed
    assert sess.get("hlm_flat_accounting_recovery_status") != FLAT_ACCOUNTING_RECOVERY_PENDING_STATUS
    record = {
        "physical_long": "0",
        "physical_short": "250",
        "trade_generation": _GEN,
        "coordinator_phase": coord.get("main_state"),
        "allowed_actions": sorted(allowed),
        "opening_writes_blocked": coord.get("opening_writes_blocked") or coord.get("authority_blocked"),
        "derive_reasons": derived.get("reasons"),
    }
    out = Path(s9_env["root"]) / "s9_coordinator_record.json"
    out.write_text(json.dumps(record, indent=2), encoding="utf-8")
    flush_execution_trace_for_tests()