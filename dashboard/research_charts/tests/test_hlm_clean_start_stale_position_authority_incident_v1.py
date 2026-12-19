"""Production incident: stale prior-generation Position Authority blocking REAL START clean_start_gate."""

from __future__ import annotations

from decimal import Decimal

import pytest

from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_flat_position_reconcile_v1 import FLAT_RECONCILE_STATUS
from research_charts.hlm_live_real_clean_start_v1 import (
    assess_automatic_clean_start_before_real_trade,
    prepare_automatic_clean_start_for_real_trade,
)
from research_charts.hlm_position_authority_v1 import CONFIRMED_ACTIVE, CONFIRMED_FLAT
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

_SYM = "DOGEUSDT"
_SID = "hlm-dogeusdt-baee881d-live"

_STALE_TG18_PA = {
    "symbol": _SYM,
    "live_setup_id": _SID,
    "trade_generation": 18,
    "current_long_qty": "500",
    "current_short_qty": "0",
    "last_confirmed_long_qty": "500",
    "last_confirmed_short_qty": "0",
    "long_state": CONFIRMED_ACTIVE,
    "short_state": CONFIRMED_FLAT,
    "evidence": ["rest_snapshot", "accounting_hint"],
    "conflicts": ["accounting_long_mismatch"],
}


def _incident_session() -> dict:
    return {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "trade_generation": 19,
        "entry_submit_status": FLAT_RECONCILE_STATUS,
        "entry_terminal_outcome": "position_flat_externally",
        "real_session_active": False,
        "pending_entry_session_active": False,
        "opening_writes_blocked": True,
        "order_map": {},
        "exit_legs": {},
        "position_authority": dict(_STALE_TG18_PA),
    }


@pytest.fixture
def env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path / "stale_pa")
    yield


def test_a_stale_tg18_authority_flat_rest_allows_clean_start(env):
    sess = _incident_session()
    gate = assess_automatic_clean_start_before_real_trade(
        sess,
        symbol=_SYM,
        live_setup_id=_SID,
        long_qty=Decimal("0"),
        short_qty=Decimal("0"),
        open_orders=[],
    )
    assert gate.get("blocked") is not True, gate
    pa = sess.get("position_authority") or {}
    assert int(pa.get("trade_generation") or 0) == 19
    assert pa.get("long_state") == CONFIRMED_FLAT
    assert Decimal(str(pa.get("current_long_qty") or "0")) == 0

    preview = {"symbol": _SYM, "live_setup_id": _SID, "trade_generation": 19, "strategy": {}, "action_lines": []}
    out = prepare_automatic_clean_start_for_real_trade(
        sess,
        preview,
        symbol=_SYM,
        live_setup_id=_SID,
        long_qty=Decimal("0"),
        short_qty=Decimal("0"),
        open_orders=[],
    )
    assert out.get("applied") is True
    assert "position_authority" in (out.get("cleared_fields") or [])


def test_b_nonzero_rest_blocks_start(env):
    sess = _incident_session()
    gate = assess_automatic_clean_start_before_real_trade(
        sess,
        symbol=_SYM,
        live_setup_id=_SID,
        long_qty=Decimal("500"),
        short_qty=Decimal("0"),
        open_orders=[],
    )
    assert gate.get("blocked") is True
    assert gate.get("reason") == "position_not_flat"


def test_c_incomplete_rest_blocks_start(env):
    sess = _incident_session()
    gate = assess_automatic_clean_start_before_real_trade(
        sess,
        symbol=_SYM,
        live_setup_id=_SID,
        long_qty=Decimal("0"),
        short_qty=Decimal("0"),
        open_orders=[],
        positions_read_ok=False,
    )
    assert gate.get("blocked") is True
    assert gate.get("reason") == "incomplete_exchange_bundle"


def test_d_stale_worker_accounting_hint_allows_gate_with_authoritative_flat_rest(env):
    """Stale worker ledger hints defer when REST + reconciled PA are authoritatively flat."""
    sess = _incident_session()
    gate = assess_automatic_clean_start_before_real_trade(
        sess,
        symbol=_SYM,
        live_setup_id=_SID,
        long_qty=Decimal("0"),
        short_qty=Decimal("0"),
        open_orders=[],
        worker_accounting={"long_qty": "500", "short_qty": "0"},
    )
    assert gate.get("blocked") is not True, gate
    pa = sess.get("position_authority") or {}
    assert pa.get("long_state") == CONFIRMED_FLAT
    assert pa.get("conflicts")


def test_d_genuine_position_authority_conflict_blocks_despite_flat_rest(env):
    from hlm.reconciliation.flat_position_lifecycle import assess_flat_release_eligibility

    flat_snap = {
        "ok": True,
        "long_qty": 0.0,
        "short_qty": 0.0,
        "open_orders_total": 0,
        "entry_open_matches": 0,
        "positions_ok": True,
        "open_orders_ok": True,
    }
    pa = {
        "long_state": CONFIRMED_ACTIVE,
        "short_state": CONFIRMED_FLAT,
        "current_long_qty": "500",
        "current_short_qty": "0",
        "conflicts": ["observed_rest_long_qty_mismatch"],
    }
    out = assess_flat_release_eligibility(
        session=_incident_session(),
        exchange_snapshot=flat_snap,
        position_authority=pa,
    )
    assert out.get("blocked") is True
    assert out.get("reason") in ("position_authority_conflict", "position_authority_long_active")


def test_d_owned_orders_block_despite_flat_rest(env):
    sess = _incident_session()
    sess["order_map"] = {
        LIVE_ENTRY_REF: {"order_id": "live-1", "exchange_status": "New", "order_link_id": "h:x:g19"}
    }
    gate = assess_automatic_clean_start_before_real_trade(
        sess,
        symbol=_SYM,
        live_setup_id=_SID,
        long_qty=Decimal("0"),
        short_qty=Decimal("0"),
        open_orders=[],
    )
    assert gate.get("blocked") is True
    assert gate.get("reason") == "owned_non_terminal_orders"