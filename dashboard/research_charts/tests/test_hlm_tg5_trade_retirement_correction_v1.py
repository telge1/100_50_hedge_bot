"""TG5-class trade retirement correction (offline, disarmed, network-isolated)."""

from __future__ import annotations

import json
from copy import deepcopy
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_live_flat_position_reconcile_v1 import (
    FLAT_RECONCILE_STATUS,
    _apply_flat_session_release,
    assess_flat_release_eligibility,
    build_flat_reconcile_snapshot,
    needs_stale_flat_reconciled_snapshot_cleanup,
    positions_bundle_from_exchange_quantities,
    reconcile_flat_position_lifecycle_session,
)
from research_charts.hlm_live_real_clean_start_v1 import (
    assess_automatic_clean_start_before_real_trade,
    complete_stale_flat_reconciled_session_cleanup,
    prepare_automatic_clean_start_for_real_trade,
)
from research_charts.hlm_live_real_store_v1 import save_real_session
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine

_SYM = "DOGEUSDT"
_SID = "hlm-dogeusdt-baee881d-live"
_SETUP = "hlm-dogeusdt-baee881d"
_TG = 5


@pytest.fixture(autouse=True)
def _iso(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path / "tg5_retire")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "0")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "0")
    monkeypatch.setenv("HLM_FORBID_LIVE_EXCHANGE_WRITES", "1")
    monkeypatch.setenv("HLM_PRIVATE_READ_ENABLED", "0")


def _flat_snap(**kw):
    base = {
        "ok": True,
        "symbol": _SYM,
        "long_qty": 0.0,
        "short_qty": 0.0,
        "open_orders_total": 0,
        "entry_open_matches": 0,
        "positions_ok": True,
        "open_orders_ok": True,
    }
    base.update(kw)
    return base


def _tg5_pa_stale_accounting() -> dict:
    return {
        "long_state": "CONFIRMED_FLAT",
        "short_state": "CONFIRMED_FLAT",
        "current_long_qty": "0",
        "current_short_qty": "0",
        "observed_rest_long_qty": "0",
        "observed_rest_short_qty": "0",
        "conflicts": ["accounting_long_mismatch", "accounting_short_mismatch"],
        "evidence": ["ws_position_observation", "accounting_hint"],
        "accounting_observed_long_qty": "500",
        "accounting_observed_short_qty": "125",
    }


def _tg5_active_session() -> dict:
    return {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "trade_generation": _TG,
        "entry_order_link_generation": 2,
        "entry_submit_status": "ORDER_CONFIRMED",
        "real_session_active": True,
        "pending_entry_session_active": False,
        "opening_writes_blocked": True,
        "order_map": {
            "live-entry": {"order_id": "entry-oid", "order_link_id": "h:bb600d70:entry:g2"},
            "ll-partial": {
                "hedge_action": "hedge_close_25",
                "exchange_status": "FILLED",
                "order_id": "tp-oid",
            },
        },
        "hedge_lifecycle_p1hfg": {
            "schema": "p1hfg_v1",
            "hedge_state": "HEDGE_FILLED",
            "tp_state": "TP_FILLED",
            "rehedge_state": "REHEDGE_FILLED",
        },
        "confirmed_position_snapshot": {
            "schema": "hlm_confirmed_position_snapshot_v1",
            "long_qty": "500",
            "short_qty": "125",
            "trade_generation": _TG,
        },
    }


def _tg5_partial_retired_session() -> dict:
    s = _tg5_active_session()
    s["real_session_active"] = False
    s["entry_submit_status"] = FLAT_RECONCILE_STATUS
    s["order_map"] = {}
    return s


def test_genuine_position_authority_conflict_still_blocked():
    sess = _tg5_active_session()
    pa = dict(_tg5_pa_stale_accounting())
    pa["long_state"] = "CONFLICTING"
    pa["conflicts"] = ["accounting_long_mismatch", "position_authority_stale"]
    out = assess_flat_release_eligibility(
        session=sess,
        exchange_snapshot=_flat_snap(),
        position_authority=pa,
        worker_accounting={"long_qty": "500", "short_qty": "125"},
    )
    assert out.get("ok") is not True
    assert out.get("reason") == "position_authority_long_conflicting"


def test_stale_accounting_conflicts_reach_recovery_path_at_authoritative_flat():
    sess = _tg5_active_session()
    sess["order_map"] = {
        "live-entry": {"order_id": "entry-oid", "order_link_id": "h:bb600d70:entry:g2", "exchange_status": "Filled"}
    }
    out = assess_flat_release_eligibility(
        session=sess,
        exchange_snapshot=_flat_snap(),
        position_authority=_tg5_pa_stale_accounting(),
        worker_accounting={"long_qty": "500", "short_qty": "125"},
    )
    assert out.get("ok") is True
    assert out.get("reason") == "flat_confirmed"


def test_apply_flat_session_release_clears_confirmed_snapshot():
    sess = _tg5_active_session()
    tg_before = int(sess["trade_generation"])
    snap = _flat_snap()
    _apply_flat_session_release(
        sess,
        preview=None,
        mapping={},
        meta={"outcome": "position_flat_externally"},
        exchange_snapshot=snap,
    )
    assert "confirmed_position_snapshot" not in sess
    assert sess.get("entry_submit_status") == FLAT_RECONCILE_STATUS
    assert int(sess["trade_generation"]) == tg_before + 1


def test_reconcile_enters_accounting_recovery_pending_without_exchange_writes(monkeypatch):
    sess = _tg5_active_session()
    sess["order_map"] = {
        "live-entry": {"order_id": "entry-oid", "order_link_id": "h:bb600d70:entry:g2", "exchange_status": "Filled"}
    }
    save_real_session(sess)
    engine = HlmWorkerEngine()
    engine._require_full = True
    st = engine.ensure_setup(_SYM, _SETUP)
    st.recorded_trade_generation = _TG
    st.accounting.long_qty = Decimal("500")
    st.accounting.short_qty = Decimal("125")

    positions_bundle = positions_bundle_from_exchange_quantities(
        symbol=_SYM, long_qty=Decimal("0"), short_qty=Decimal("0")
    )
    open_orders_bundle = {"ok": True, "orders": []}
    exchange_snapshot = build_flat_reconcile_snapshot(
        symbol=_SYM,
        live_setup_id=_SID,
        session=sess,
        positions_bundle=positions_bundle,
        open_orders_bundle=open_orders_bundle,
    )

    monkeypatch.setattr(
        "hlm.reconciliation.flat_position_lifecycle.accounting_deficits_for_session",
        lambda *a, **k: [{"needs_recovery": True, "order_id": "tp-oid", "reason": "fixture_deficit"}],
    )
    out = reconcile_flat_position_lifecycle_session(
        symbol=_SYM,
        live_setup_id=_SID,
        session=sess,
        executor=None,
        exchange_snapshot=exchange_snapshot,
        positions_bundle=positions_bundle,
        open_orders_bundle=open_orders_bundle,
        worker_state=st,
    )
    assert out.get("released") is True
    assert out.get("accounting_recovery_pending") is True
    assert out.get("actual_exchange_writes", 0) == 0
    assert "confirmed_position_snapshot" not in sess


def test_partial_tg5_historical_cleanup_without_extra_generation_increment():
    sess = _tg5_partial_retired_session()
    assert needs_stale_flat_reconciled_snapshot_cleanup(sess, exchange_snapshot=_flat_snap())
    tg_before = int(sess["trade_generation"])
    cleared = complete_stale_flat_reconciled_session_cleanup(sess)
    assert cleared
    assert "confirmed_position_snapshot" not in sess
    assert int(sess["trade_generation"]) == tg_before
    assert sess.get("entry_submit_status") == FLAT_RECONCILE_STATUS


def test_clean_start_after_canonical_retirement_unblocks_second_trade():
    sess = deepcopy(_tg5_partial_retired_session())
    complete_stale_flat_reconciled_session_cleanup(sess)
    preview = {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "trade_generation": _TG,
        "strategy": {"planned_long_qty": "500", "entry_type": "Market"},
        "action_lines": [],
    }
    gate = assess_automatic_clean_start_before_real_trade(
        sess,
        symbol=_SYM,
        live_setup_id=_SID,
        long_qty=Decimal("0"),
        short_qty=Decimal("0"),
        open_orders=[],
    )
    assert gate.get("blocked") is not True, gate
    prep = prepare_automatic_clean_start_for_real_trade(
        sess,
        preview,
        symbol=_SYM,
        live_setup_id=_SID,
        long_qty=Decimal("0"),
        short_qty=Decimal("0"),
        open_orders=[],
        chart_session=SimpleNamespace(drawings=MagicMock(get_drawings=lambda *a, **k: [])),
    )
    assert prep.get("applied") is True
    assert "confirmed_position_snapshot" not in prep["session"]